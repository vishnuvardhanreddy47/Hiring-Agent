# Recruitment Screening & Interview Scheduling Pipeline (Multi-Agent System)

## Web app (frontend + backend)
```bash
cd recruitment_pipeline
python server.py --open        # then visit http://127.0.0.1:8000
```
No installs needed (Python 3.10+ standard library). Use `--port 9000` if 8000 is busy.
* **Backend** `server.py`: serves the frontend and exposes `GET /api/sample`, `POST /api/run`, `GET /api/health`. `/api/run` writes the submitted job description, resumes and availability to a temp folder, runs the 5-agent pipeline and returns the shortlist, bias review, parsed pool, agent trace and tool calls as JSON.
* **Frontend** `web/` (index.html, style.css, app.js, vanilla JS): upload/paste resumes, edit the JD, run, watch the agent pipeline light up, expand per-requirement evidence, download the report.

The command-line version below still works unchanged.

Takes a job description + a folder of resumes -> produces a **ranked shortlist with one-line rationales and interview slots**.

## Run (Python 3.10+, no installs needed)
```bash
cd recruitment_pipeline
python main.py                 # offline run, uses data/ samples, writes output/
python main.py --trace         # also print every agent step
python main.py --demo-bias     # shows the Bias-Guard catching & fixing a biased rationale
python -m unittest discover -s tests -v
```
Outputs (folder `output/`): `ranked_shortlist.md`, `ranked_shortlist.json`, `trace.json`, `memory_snapshot.json`.

Your own data: `python main.py --jd my_jd.txt --resumes my_resume_folder --availability my_slots.json`
(.txt/.md resumes; .pdf too after `pip install pypdf`).

### Optional: Semantic Kernel + LLM
```bash
pip install semantic-kernel
python main.py --use-sk                         # tools are invoked via kernel.invoke()
export OPENAI_API_KEY=sk-...                    # or AZURE_OPENAI_* variables
python main.py --use-sk --llm --trace           # LLM writes the one-line rationales
```

## Architecture (sequential pipeline)
```
 PipelineCoordinator
   |-> ParserAgent ->  MatcherAgent -> RankerAgent -> BiasGuardReviewer -> SchedulerAgent
                                           ^----feedback loop----|
          all stages read/write ONE shared memory (candidate pool + retrieval index + event log)
          tools: RetrievalPlugin (grounded evidence), CalendarPlugin (availability + booking)
```
## Agentic concepts used
Specialised role agents - sequential orchestration - shared memory (short-term pool, episodic trace, semantic retrieval index, JSON persistence) - tool use via plugins (Semantic Kernel `@kernel_function`) - grounded retrieval (evidence quoted from the resume) - reflection/self-correction loop (reviewer -> ranker) - guardrails and privacy by design - stage gates, fault tolerance, escalation to human - observability (trace) - pluggable LLM with deterministic fallback.
