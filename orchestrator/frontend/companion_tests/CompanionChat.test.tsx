import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CompanionChat } from "../src/routes/CompanionChat";
import * as api from "../src/lib/api";
import type { CompanionChatState, CompanionEngagement } from "../src/lib/api";

vi.mock("../src/lib/api", () => ({
  getCompanionChat: vi.fn(), askCompanionChat: vi.fn(),
  clearCompanionChat: vi.fn(), saveCompanionPriorities: vi.fn(),
}));

const model = "synthetic:latest";
const init: CompanionChatState = { enabled: true, model, messages: [], priorities: [] };
const engagement: CompanionEngagement = {
  id:"synthetic", target:"https://example.invalid/", status:"initialized",
  current_phase:"not_started", phases_completed:[], testing_started:false, active:true,
  updated_at:"2026-12-23T12:00:00Z",
  documents:[
    {name:"findings.md",label:"Findings and evidence",bytes:60,updated_at:"2026-12-23T12:00:00Z"},
    {name:"log.md",label:"Engagement log",bytes:40,updated_at:"2026-12-23T12:00:00Z"},
  ],
};
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api.getCompanionChat).mockResolvedValue(init);
  vi.mocked(api.askCompanionChat).mockImplementation(async (_token,_id,question,documents) => ({
    ...init,
    messages:[{role:"user",content:question},{role:"assistant",content:'<img src="https://example.invalid/" />',
      model,sources:documents.map(name=>({name,truncated:true,updated_at:engagement.updated_at}))}],
  }));
  vi.mocked(api.saveCompanionPriorities).mockImplementation(async (_token,_id,priorities) => ({...init,priorities}));
  vi.mocked(api.clearCompanionChat).mockResolvedValue(init);
});
afterEach(cleanup);

describe("Independent engagement chat", () => {
  it("submits only selected documents and renders the answer as plain text", async () => {
    const {container} = render(<CompanionChat token="local-token" engagement={engagement}/>);
    expect(await screen.findByText("Local model: synthetic:latest")).toBeInTheDocument();
    expect(screen.getByLabelText("Findings and evidence")).toBeChecked();
    expect(screen.getByLabelText("Engagement log")).not.toBeChecked();
    fireEvent.change(screen.getByLabelText("Question"), {target:{value:"Explain evidence"}});
    fireEvent.click(screen.getByRole("button",{name:"Ask assistant"}));
    expect(await screen.findByText('<img src="https://example.invalid/" />')).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(api.askCompanionChat).toHaveBeenCalledWith("local-token",engagement.id,"Explain evidence",["findings.md"]);
    expect(screen.getByText("Context supplied: findings.md (excerpt limited)")).toBeInTheDocument();
  });

  it("supports explicit document selection", async () => {
    render(<CompanionChat token="local-token" engagement={engagement}/>);
    await screen.findByText(/Local model:/);
    fireEvent.click(screen.getByLabelText("Findings and evidence"));
    fireEvent.click(screen.getByLabelText("Engagement log"));
    fireEvent.change(screen.getByLabelText("Question"), {target:{value:"Review the log"}});
    fireEvent.click(screen.getByRole("button",{name:"Ask assistant"}));
    await waitFor(()=>expect(api.askCompanionChat).toHaveBeenCalledWith("local-token",engagement.id,"Review the log",["log.md"]));
  });

  it("disables chat without local configuration but leaves review priorities available", async () => {
    vi.mocked(api.getCompanionChat).mockResolvedValue({...init,enabled:false,model:""});
    render(<CompanionChat token="local-token" engagement={engagement}/>);
    expect(await screen.findByText("Local model not configured")).toBeInTheDocument();
    expect(screen.getByRole("button",{name:"Ask assistant"})).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Add a review priority"),{target:{value:"Review report evidence"}});
    fireEvent.click(screen.getByRole("button",{name:"Add priority"}));
    expect(await screen.findByText("Review report evidence")).toBeInTheDocument();
    expect(api.saveCompanionPriorities).toHaveBeenCalledWith("local-token",engagement.id,["Review report evidence"]);
    expect(api.askCompanionChat).not.toHaveBeenCalled();
  });

  it("loads prior history and can clear it with explicit confirmation", async () => {
    vi.mocked(api.getCompanionChat).mockResolvedValue({...init,messages:[{role:"user",content:"Prior question"},{role:"assistant",content:"Prior answer"}]});
    const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
    try{
      render(<CompanionChat token="local-token" engagement={engagement}/>);
      expect(await screen.findByText("Prior answer")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button",{name:"Clear chat"}));
      await waitFor(()=>expect(screen.queryByText("Prior answer")).toBeNull());
      expect(confirm).toHaveBeenCalled();
      expect(api.clearCompanionChat).toHaveBeenCalledWith("local-token",engagement.id);
    }finally{confirm.mockRestore();}
  });

  it("shows a recoverable local model error without losing the question", async () => {
    vi.mocked(api.askCompanionChat).mockRejectedValue(new Error("Local Ollama unavailable"));
    render(<CompanionChat token="local-token" engagement={engagement}/>);
    await screen.findByText(/Local model:/);
    fireEvent.change(screen.getByLabelText("Question"), {target:{value:"Review report"}});
    fireEvent.click(screen.getByRole("button",{name:"Ask assistant"}));
    expect(await screen.findByRole("alert")).toHaveTextContent("Local Ollama unavailable");
    expect(screen.getByLabelText("Question")).toHaveValue("Review report");
    expect(screen.getByRole("button",{name:"Ask assistant"})).toBeEnabled();
  });
});
