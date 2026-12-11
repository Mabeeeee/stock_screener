import { describe, expect, it } from 'vitest'
import { historyFor, NdjsonReader, renderMarkdown, type ChatTurn } from './ai'

describe('flux NDJSON', () => {
  it('lignes coupées n’importe où, plusieurs lignes d’un coup', () => {
    const r = new NdjsonReader()
    expect(r.push('{"type":"sta')).toEqual([])
    expect(r.push('tus","text":"a"}\n{"type":"text","text":"b')).toEqual([{ type: 'status', text: 'a' }])
    expect(r.push('é"}\n\n{"type":"done"}\n')).toEqual([{ type: 'text', text: 'bé' }, { type: 'done' }])
    expect(r.flush()).toEqual([])
  })
  it('dernière ligne sans retour à la ligne', () => {
    const r = new NdjsonReader()
    r.push('{"type":"done"}')
    expect(r.flush()).toEqual([{ type: 'done' }])
  })
})

describe('historique envoyé au modèle', () => {
  it('échanges complets et dernière question ; sans erreurs ni réponses vides', () => {
    const turns: ChatTurn[] = [
      { role: 'user', content: 'Q1' },
      { role: 'assistant', content: 'R1' },
      { role: 'user', content: 'Q2' },
      { role: 'assistant', content: '', error: 'Ollama injoignable' },
      { role: 'user', content: 'Q3' },
    ]
    expect(historyFor(turns)).toEqual([
      { role: 'user', content: 'Q1' },
      { role: 'assistant', content: 'R1' },
      { role: 'user', content: 'Q3' },
    ])
  })
})

describe('Markdown', () => {
  it('titres, listes, gras, paragraphes', () => {
    const html = renderMarkdown('### Valorisation\nLe **PER** est *bas*.\nSuite.\n\n- un\n- deux\n1. premier')
    expect(html).toBe(
      '<h4>Valorisation</h4><p>Le <strong>PER</strong> est <em>bas</em>.<br>Suite.</p>' +
        '<ul><li>un</li><li>deux</li></ul><ol><li>premier</li></ol>',
    )
  })
  it('échappe le HTML', () => {
    expect(renderMarkdown('<img src=x onerror=alert(1)> & "ok"')).toBe(
      '<p>&lt;img src=x onerror=alert(1)&gt; &amp; &quot;ok&quot;</p>',
    )
  })
  it('un astérisque isolé reste tel quel', () => {
    expect(renderMarkdown('3 * 4 et 5*')).toBe('<p>3 * 4 et 5*</p>')
  })
})
