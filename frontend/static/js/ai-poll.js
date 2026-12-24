// Polls an AI job until it finishes. fetchJob(id) returns the job JSON from /api/ai/jobs/{id}.
async function pollJob(jobId, fetchJob, intervalMs = 2000) {
  for (;;) {
    const job = await fetchJob(jobId);
    if (job.status === 'done') return job;
    if (job.status === 'failed') throw new Error(job.error || 'AI job failed');
    await new Promise(resolve => setTimeout(resolve, intervalMs));
  }
}

if (typeof module !== 'undefined') module.exports = { pollJob };
