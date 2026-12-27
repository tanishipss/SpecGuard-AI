import { useQuery } from '@tanstack/react-query'
import { fetchEvalAblation, fetchEvalRun } from '../api/client'

export function useEvalRun() {
  return useQuery({
    queryKey: ['eval-run'],
    queryFn: fetchEvalRun,
    retry: false,
    // GET /eval/run calls Gemini and Ragas, so it must only run when asked:
    // never on page load, focus or reconnect. Call refetch() to start it.
    enabled: false,
    staleTime: Infinity,
    gcTime: Infinity,
  })
}

export function useEvalAblation() {
  return useQuery({
    queryKey: ['eval-ablation'],
    queryFn: fetchEvalAblation,
    retry: false,
  })
}
