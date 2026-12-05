# 0006 — Study Coach: the first agent that works in a loop

- Status: accepted
- Date: 2026-12-05

## Context

The Grammar, Vocabulary, Cultural, Conversation and Pronunciation agents each send one prompt and get one
answer. Our code decides what happens next (the orchestrator is rule-based). That is a workflow, not an agent.
The course asks for an agent that works in a loop: the model decides which step comes next, sees the result,
and decides again until the goal is reached.

## Decision

Add a Study Coach behind `POST /agents/coach/plan`. It plans the learner's next practice session.

- **The loop** lives in `services/agents/coach.py` (`StudyCoach.run`). Each round sends the whole message list
  and the tool schemas to the model. If the reply has `tool_calls`, every call is run and its result is added
  as a `tool` message with the matching `tool_call_id`, then the next round starts. A reply without tool calls
  is the final plan.
- **A hard stop.** After `COACH_MAX_ROUNDS` rounds (default 6) the model gets one last request with
  `tool_choice: "none"` and is told to answer now. The tool list is still sent, because some providers reject a
  history with tool calls when no tools are defined. `finished: false` in the response shows this happened.
- **Tools are read-only and bound to the learner.** `list_lessons`, `get_lesson_words`, `get_weak_words` and
  `get_recent_activity` get the user id and language pair from the server, never from the model, so the model
  cannot read another learner's data even if the goal text tries to make it.
- **Errors go back to the model.** Unknown tools, broken JSON arguments, unknown argument names and bad lesson
  ids return `Error: …` as the tool result, so the model can correct itself in the next round.
- **Results are cut** to 3000 characters so one tool cannot fill the context window.
- **No invented lessons.** Plan steps with a lesson id that does not exist get `lesson_id: null`.
- **Limits and monitoring.** The whole run goes through `AgentOrchestrator.ask`: one plan is one AI answer
  for the daily limit, uses the shared concurrency gate and is logged in `ai_usage` as agent `coach`
  (tokens of all rounds summed). The plan is saved as a learning outcome; the chat itself is not stored.
- **Model choice.** `COACH_MODELS` can list models that are good at tool calling; it falls back to
  `AGENT_MODELS`. Requests with tools send `provider.require_parameters: true` so OpenRouter only routes to
  providers that support tools.
- **Transcript for debugging.** The response has a `trace` of every tool call with its arguments and a preview
  of the result.

## Not now

- The Staff room still shows the five original agents; `coach` calls are left out of its lists until the
  scene gets a sixth character.
- Tools that change data (for example "start this lesson") wait until we decide how the learner approves them.

## Alternatives

- **A rule-based planner** (weakest words → their lesson → Match). Cheaper and predictable, but not an agent,
  and it cannot react to the learner's own goal text.
- **Ask the model once with all data in the prompt.** Simpler, but every request would load all lessons and
  history, even when the model needs only part of it.
