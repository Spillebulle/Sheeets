// How a job is shown.  A bar fills only when the count is known; an unknown
// amount is an empty track, never an animation (STYLE-GUIDE §7.18).

export type Job = {
  id: string; piece_id: string; state: "queued" | "running" | "done" | "failed";
  stage: string; done: number | null; total: number | null; last_line: string;
  error: string; version_id: string | null; created: number; finished: number | null;
  /** What it reads: the music, or only the titles round it (an older server says nothing). */
  mode?: "full" | "front";
};

export function describe(job: Job): { label: string; fraction: number | null } {
  switch (job.state) {
    case "queued":
      return { label: "Queued", fraction: null };
    case "failed":
      return { label: `Failed: ${job.error || "the worker gave no reason"}`, fraction: null };
    case "done":
      return { label: "Done", fraction: 1 };
  }
  const stage = job.stage || "Starting";
  if (job.total && job.done !== null) {
    return { label: `${stage} · ${job.done} of ${job.total}`, fraction: job.done / job.total };
  }
  return { label: stage, fraction: null };
}
