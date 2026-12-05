import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import CoachPanel from "./CoachPanel";

test("the coach shows its plan and how it decided", async () => {
  const fetchMock = vi.fn(async () => ({
    ok:   true,
    json: async () => ({
      available: true,
      summary:   "Repasa las palabras de trabajo.",
      steps:     [{ activity: "match", lesson_id: 3, lesson_title: "Jobs", minutes: 1, reason: "Fallas mucho «doctor»." }],
      trace:     [
        { step: 1, tool: "get_weak_words", arguments: "{}", ok: true, result_preview: "[]" },
        { step: 2, tool: "get_lesson_words", arguments: "{\"lesson_id\": 99}", ok: false, result_preview: "Error: lesson 99 does not exist" },
      ],
      rounds:          3,
      finished:        true,
      model:           "fake/model",
      message:         null,
      remaining_today: 28,
    }),
  }));
  vi.stubGlobal("fetch", fetchMock);
  render(<MemoryRouter><CoachPanel learning="eng" native="spa" /></MemoryRouter>);

  fireEvent.click(screen.getByText("Plan my session"));

  expect(await screen.findByText("Repasa las palabras de trabajo.")).toBeInTheDocument();
  expect(screen.getByText(/Jobs/)).toBeInTheDocument();
  expect(screen.getByText(/2 tool calls in 3 rounds/)).toBeInTheDocument();
  expect(screen.getByText(/lesson 99 does not exist/)).toBeInTheDocument();
  const body = JSON.parse((fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].body as string);
  expect(body).toEqual({ learning: "eng", native: "spa", goal: null, minutes: 10 });
  vi.unstubAllGlobals();
});
