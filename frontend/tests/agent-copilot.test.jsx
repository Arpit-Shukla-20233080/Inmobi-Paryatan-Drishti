import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "@/App";
import { askAssistant, read } from "@/services/api";
import { approveAgentAction, runAgentTriage } from "@/services/agentApi";

vi.mock("@/services/api", () => ({
  api: { defaults: { baseURL: "http://127.0.0.1:8000/api/v1" } },
  read: vi.fn(),
  askAssistant: vi.fn(),
  warmAssistant: vi.fn(),
  parseEnvelope: (b) => b,
}));

vi.mock("@/services/agentApi", () => ({
  runAgentTriage: vi.fn(),
  triageProject: vi.fn(),
  runCrossDocAudit: vi.fn(),
  stageEscalationNotice: vi.fn(),
  stageVerificationTask: vi.fn(),
  stageReviewBrief: vi.fn(),
  approveAgentAction: vi.fn(),
  dismissAgentAction: vi.fn(),
  updateFollowUpTask: vi.fn(),
  openNoticePdf: vi.fn(),
}));

vi.mock("@/components/ProjectMap", () => ({ default: () => <div>Map mock</div> }));

const DAY = "2026-11-24";
const env = (data) => ({
  request_id: "req-1",
  data,
  review_date: DAY,
  data_revision: "rev/1",
  freshness_status: "CURRENT",
  meta: { source_revision: 1, monitoring: "CURRENT", retrieval: "CURRENT" },
  warnings: [],
});

const stagedEscalation = {
  action_id: 101,
  action_type: "ESCALATION_NOTICE",
  status: "PENDING_APPROVAL",
  project_id: "SYN-P0006",
  milestone_id: "SYN-P0006-M02",
  district: "Chitrakoot",
  owner_role: "UPSTDC EE",
  priority: "CRITICAL",
  title: "Escalation Notice · SYN-P0006 (Chitrakoot)",
  summary: "Hidden GREEN contradiction on SYN-P0006-M02 retro-reflective sheeting.",
  payload: {
    clauses: ["UP PWFD 314 Clause 44"],
    memo_text: "SHOW-CAUSE MEMO SYN-P0006",
  },
  result_data: {},
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({}) })));
  read.mockImplementation(async (path) => {
    if (path === "/system/status") {
      return { storage_ready: true, ai_available: true, llm_provider: "openai", primary_model: "gpt-4o-mini" };
    }
    if (path === "/assistant/status") {
      return env({ mcp_ready: true, bge_ready: true, qwen_ready: true, busy: false, provider: "openai", active_model: "gpt-4o-mini" });
    }
    if (path === "/dashboard/summary") {
      return env({
        total_projects: 50,
        total_milestones: 159,
        hidden_green_milestones: 8,
        upcoming_milestones: 12,
        decision_counts: { INSUFFICIENT_EVIDENCE: 2 },
        financial_totals: { utilization_pct: "64.2" },
      });
    }
    if (path === "/agent/actions") {
      return env({ items: [stagedEscalation], pending_count: 1, executed_count: 0, total: 1 });
    }
    if (path === "/agent/tasks") {
      return env({ items: [], total: 0 });
    }
    return env({ items: [], next_offset: null });
  });
});

describe("agentic governance UI & copilot dock", () => {
  it("shows OpenAI status, renders staged AI ActionCard on Overview, and executes approval", async () => {
    approveAgentAction.mockResolvedValueOnce(
      env({
        ...stagedEscalation,
        status: "EXECUTED",
        result_data: { dispatch_reference: "UPTD/ESC/20261124/SYN-P0006/0101" },
      })
    );
    render(<MemoryRouter initialEntries={["/"]}><App /></MemoryRouter>);

    fireEvent.click(await screen.findByRole("button",{name:"Portfolio investigations"}));
    fireEvent.click(await screen.findByRole("button",{name:"Pending approvals"}));
    expect(await screen.findByText("Autonomous AI Action Queue")).toBeVisible();
    expect(await screen.findByText(/Escalation Notice · SYN-P0006/)).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Approve & Execute" }));
    await waitFor(() => expect(approveAgentAction).toHaveBeenCalledWith(101, expect.any(Object)));
    expect(await screen.findByText("Approved & Executed")).toBeVisible();
    expect(screen.getByText("UPTD/ESC/20261124/SYN-P0006/0101")).toBeVisible();
  });

  it("runs autonomous portfolio scan from Overview", async () => {
    runAgentTriage.mockResolvedValueOnce(
      env({ projects_audited: 50, findings_detected: 12, staged_count: 4, staged_actions: [stagedEscalation] })
    );
    render(<MemoryRouter initialEntries={["/"]}><App /></MemoryRouter>);
    fireEvent.click(await screen.findByRole("button",{name:"Portfolio investigations"}));
    fireEvent.click(await screen.findByRole("button",{name:"Pending approvals"}));
    const btn = await screen.findByRole("button", { name: /Run Autonomous AI Scan/ });
    fireEvent.click(btn);
    await waitFor(() => expect(runAgentTriage).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/AI audited 50 projects/)).toBeVisible();
  });

  it("opens persistent AI Copilot Dock, submits command, and applies ui_command navigation", async () => {
    askAssistant.mockResolvedValueOnce(
      env({
        request_id: "req-1",
        answer_status: "ANSWERED",
        answer_text: "Focused Chitrakoot on the map and staged escalation.",
        resolved_context: { project_id: "SYN-P0006", review_date: DAY, risk_window_days: 14 },
        intent: "RISK_LOOKUP",
        retrieval_strategy: "AGENTIC",
        citation_ids: [],
        citations: [],
        claims: [],
        validation: {
          request_id: "req-1",
          validation_policy_version: "local-evidence/1",
          validation_status: "PASSED",
          supported_claims: 1,
          validated_citation_count: 0,
          validation_duration_ms: 0.2,
          decisions: [],
        },
        proposed_actions: [stagedEscalation],
        ui_command: { route: "/map", district: "Chitrakoot", project_id: "SYN-P0006" },
        llm_provider: "openai",
        llm_model: "gpt-4o-mini",
        tool_call_count: 2,
        model_call_count: 2,
        duration_ms: 420,
      })
    );

    render(<MemoryRouter initialEntries={["/"]}><App /></MemoryRouter>);
    const toggle = await screen.findByRole("button", { name: /AI Copilot/ });
    fireEvent.click(toggle);

    const dock = await screen.findByRole("complementary", { name: "AI Governance Copilot" });
    expect(dock).toBeVisible();

    const input = screen.getByRole("textbox", { name: "Command or ask AI Copilot" });
    fireEvent.change(input, { target: { value: "Show Chitrakoot hidden risks and stage escalation" } });
    fireEvent.click(screen.getByRole("button", { name: "Run AI command" }));

    await waitFor(() => expect(askAssistant).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Workspace updated:.*District Chitrakoot/)).toBeVisible();
  });
});
