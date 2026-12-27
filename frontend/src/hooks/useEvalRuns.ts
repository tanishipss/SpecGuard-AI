import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { checkEvalClaims, createEvalRun, fetchEvalDataset, getEvalCase, getEvalRun, listEvalRuns, resumeEvalRun } from '../api/client'
import { isActive } from '../lib/evalFormat'

const POLL_MS = 2000

export function useEvalDataset() {
  return useQuery({ queryKey: ['eval-dataset'], queryFn: fetchEvalDataset })
}

export function useEvalRuns() {
  return useQuery({
    queryKey: ['eval-runs'],
    queryFn: listEvalRuns,
    retry: false,
    refetchInterval: (query) => (query.state.data?.some((run) => isActive(run.status)) ? POLL_MS : false),
  })
}

export function useEvalRunDetail(runId: string) {
  return useQuery({
    queryKey: ['eval-runs', runId],
    queryFn: () => getEvalRun(runId),
    retry: false,
    refetchInterval: (query) => (query.state.data && isActive(query.state.data.status) ? POLL_MS : false),
  })
}

export function useEvalCase(runId: string, resultId: string) {
  return useQuery({
    queryKey: ['eval-case', runId, resultId],
    queryFn: () => getEvalCase(runId, resultId),
    retry: false,
  })
}

export function useCreateEvalRun() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: createEvalRun,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['eval-runs'] }),
  })
}

export function useResumeEvalRun() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: resumeEvalRun,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['eval-runs'] }),
  })
}

export function useCheckClaims(runId: string, resultId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => checkEvalClaims(runId, resultId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['eval-case', runId, resultId] }),
  })
}
