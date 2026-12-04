// Client de l'API locale. Le frontend ne parle qu'à elle (jamais directement aux sources de données).

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
  }
}

async function get<T>(path: string): Promise<T> {
  const response = await fetch(`/api${path}`)
  if (!response.ok) {
    throw new ApiError(response.status, `${response.status} sur ${path}`)
  }
  return (await response.json()) as T
}

export interface Status {
  version: string
  quotes_as_of: string | null
  data_source: string
}

export const api = {
  status: () => get<Status>('/status'),
}
