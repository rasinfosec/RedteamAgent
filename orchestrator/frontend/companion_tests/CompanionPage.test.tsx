import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CompanionPage } from "../src/routes/CompanionPage";
import { Sidebar } from "../src/components/shell/Sidebar";
import * as api from "../src/lib/api";
import type { CompanionEngagement } from "../src/lib/api";

vi.mock("../src/lib/api", () => ({
  getCompanionAccount: vi.fn(),
  listCompanionEngagements: vi.fn(),
  getCompanionDocument: vi.fn(),
  getCompanionNotes: vi.fn(),
  saveCompanionNotes: vi.fn(),
  getCompanionChat: vi.fn(),
  askCompanionChat: vi.fn(),
  clearCompanionChat: vi.fn(),
  saveCompanionPriorities: vi.fn(),
}));

const engagement: CompanionEngagement = {
  id: "synthetic-one", target: "https://example.invalid/", status: "initialized",
  current_phase: "not_started", phases_completed: [], testing_started: false,
  active: true, updated_at: "2026-12-23T12:00:00Z",
  documents: [{ name: "findings.md", label: "Findings and evidence", bytes: 52, updated_at: "2026-12-23T12:00:00Z" }],
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api.getCompanionAccount).mockResolvedValue({ id: 1, username: "tester" });
  vi.mocked(api.listCompanionEngagements).mockResolvedValue({ engagements: [engagement], limited: false });
  vi.mocked(api.getCompanionDocument).mockResolvedValue({
    name: "findings.md", content: '<img src="https://example.invalid/" />',
    truncated: false, updated_at: engagement.updated_at,
  });
  vi.mocked(api.getCompanionNotes).mockResolvedValue({ content: "" });
  vi.mocked(api.getCompanionChat).mockResolvedValue({ enabled: true, model: "synthetic:latest", messages: [], priorities: [] });
  vi.mocked(api.saveCompanionNotes).mockImplementation(async (_token, _id, content) => ({ content }));
});
afterEach(cleanup);

describe("CLI companion", () => {
  it("renders the selected engagement and displays untrusted content as plain text", async () => {
    const { container } = render(<CompanionPage token="synthetic" />);
    expect(await screen.findByText("not_started", { exact: true })).toBeInTheDocument();
    expect(await screen.findByText('<img src="https://example.invalid/" />')).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByRole("button", { name: "Download document" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: /start testing/i })).toBeNull();
  });
  it("saves only the web-side notes for the selected engagement", async () => {
    render(<CompanionPage token="synthetic" />);
    const notes = await screen.findByLabelText(/Notes are saved only/);
    await waitFor(() => expect(notes).toBeEnabled());
    fireEvent.change(notes, { target: { value: "Human review note" } });
    fireEvent.click(screen.getByRole("button", { name: "Save notes" }));
    expect(await screen.findByText("Notes saved in the web application.")).toBeInTheDocument();
    expect(api.saveCompanionNotes).toHaveBeenCalledWith("synthetic", engagement.id, "Human review note");
  });
  it("shows a useful disabled-state message without exposing engagement data", async () => {
    vi.mocked(api.listCompanionEngagements).mockRejectedValue(new Error("CLI companion is not configured"));
    render(<CompanionPage token="synthetic" />);
    expect(await screen.findByText("CLI companion unavailable")).toBeInTheDocument();
    expect(await screen.findByText("1")).toBeInTheDocument();
    expect(api.getCompanionDocument).not.toHaveBeenCalled();
  });
  it("does not offer a misleading partial document download", async () => {
    vi.mocked(api.getCompanionDocument).mockResolvedValue({
      name: "findings.md", content: "Partial content", truncated: true, updated_at: engagement.updated_at,
    });
    render(<CompanionPage token="synthetic" />);
    expect(await screen.findByText(/Preview limited/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download document" })).toBeDisabled();
  });
  it("keeps existing web-run navigation available next to companion navigation", () => {
    const onNewRun = vi.fn();
    const onCompanion = vi.fn();
    render(<Sidebar runs={[]} selectedRunId={null} onSelectRun={vi.fn()} onNewRun={onNewRun}
      username="tester" onLogout={vi.fn()} projectIdForRun={() => 1} onCompanion={onCompanion} />);
    fireEvent.click(screen.getByRole("button", { name: /NEW RUN/i }));
    fireEvent.click(screen.getByRole("button", { name: /CLI ENGAGEMENTS/i }));
    expect(onNewRun).toHaveBeenCalledTimes(1);
    expect(onCompanion).toHaveBeenCalledTimes(1);
  });
});
