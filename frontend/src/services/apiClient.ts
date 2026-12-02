import { apiRequest } from './api'

export async function getHealth(): Promise<{ status: string }> {
  return apiRequest<{ status: string }>('/health')
}