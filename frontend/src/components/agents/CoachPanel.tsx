import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { planWithCoach, type CoachPlan, type CoachStep } from "../../lib/agentsApi";
import type { LangCode } from "../../lib/lessonsApi";
import { TRAININGS } from "../../lib/trainings";
import Alert from "../ui/Alert";

const FREE_PRACTICE: Record<CoachStep["activity"], string> = {
  match:     "/game",
  shuffle:   "/sentence-builder",
  picture:   "/mnemonics",
  pronounce: "/lessons",
};

const TOOL_LABELS: Record<string, string> = {
  list_lessons:        "Looked at your topics",
  get_lesson_words:    "Read the words of a topic",
  get_weak_words:      "Checked your hardest words",
  get_recent_activity: "Checked what you did lately",
};

export default function CoachPanel({ learning, native }: { learning: LangCode; native: LangCode }) {
  const navigate = useNavigate();
  const [goal, setGoal] = useState("");
  const [plan, setPlan] = useState<CoachPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const ask = async () => {
    setLoading(true);
    setError(null);
    try {
      setPlan(await planWithCoach(learning, native, goal));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The coach could not answer.");
    } finally {
      setLoading(false);
    }
  };

  const open = (step: CoachStep) => navigate(step.lesson_id ? `/lessons/${step.lesson_id}` : FREE_PRACTICE[step.activity]);

  return (
    <section className="way coach" aria-labelledby="coach-title">
      <span className="eyebrow">Study coach · AI agent</span>
      <h2 id="coach-title" className="h2">What should I practise now?</h2>
      <div className="row coach__ask">
        <input
          className="input"
          value={goal}
          maxLength={300}
          placeholder="Optional: I have 10 minutes and keep forgetting job words"
          onChange={event => setGoal(event.target.value)}
          aria-label="Your goal"
        />
        <button className="btn btn--primary" onClick={ask} disabled={loading}>
          {loading ? "Thinking…" : "Plan my session"}
        </button>
      </div>

      {error && <Alert type="error" message={error} />}
      {plan && !plan.available && <p className="muted" role="status">{plan.message}</p>}

      {plan?.available && (
        <div className="coach__plan" aria-live="polite">
          {plan.summary && <p>{plan.summary}</p>}
          <ol className="coach__steps">
            {plan.steps.map((step, index) => {
              const info = TRAININGS.find(training => training.id === step.activity);
              return (
                <li key={index} className="coach__step">
                  <button className="coach__step-button" onClick={() => open(step)}>
                    <b>{info?.icon} {info?.title ?? step.activity}</b>
                    {step.lesson_title && <span> · {step.lesson_title}</span>}
                    <span className="small muted"> · {step.minutes} min</span>
                  </button>
                  {step.reason && <p className="small muted">{step.reason}</p>}
                </li>
              );
            })}
          </ol>
          <details className="coach__trace">
            <summary className="small">
              How the coach decided: {plan.trace.length} tool calls in {plan.rounds} rounds
              {!plan.finished && " (stopped at the limit)"}
            </summary>
            <ol className="small">
              {plan.trace.map((step, index) => (
                <li key={index} className={step.ok ? "" : "coach__trace-error"}>
                  Round {step.step}: {TOOL_LABELS[step.tool] ?? step.tool}
                  <code> {step.tool}({step.arguments})</code>
                  {!step.ok && <span> → {step.result_preview}</span>}
                </li>
              ))}
            </ol>
          </details>
        </div>
      )}
    </section>
  );
}
