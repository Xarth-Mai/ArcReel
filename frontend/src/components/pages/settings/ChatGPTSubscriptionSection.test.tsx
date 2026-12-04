import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { API } from "@/api";

import { ChatGPTSubscriptionSection } from "./ChatGPTSubscriptionSection";

describe("ChatGPTSubscriptionSection", () => {
  afterEach(() => vi.restoreAllMocks());

  it("从本地导入说明刷新为当前账号和授权模型", async () => {
    const user = userEvent.setup();
    vi.spyOn(API, "getChatGPTSubscription")
      .mockResolvedValueOnce({ configured: true, connected: false, email: null, models: [] })
      .mockResolvedValueOnce({
        configured: true,
        connected: true,
        email: "creator@example.com",
        models: [{ slug: "gpt-example", display_name: "GPT Example" }],
      });

    render(<ChatGPTSubscriptionSection />);

    expect(await screen.findByText(/通过 SSH/)).toBeInTheDocument();
    expect(screen.getByText(/scripts.chatgpt_subscription login --allow-background --transfer/)).toBeInTheDocument();
    expect(screen.getByText(/scripts.chatgpt_subscription import --allow-background/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "刷新" }));
    expect(await screen.findByText("creator@example.com")).toBeInTheDocument();
    expect(screen.getByRole("listitem")).toHaveTextContent("GPT Example gpt-example");
  });

  it("模型目录不可用时仍可断开，并如实显示远端撤销未确认", async () => {
    const user = userEvent.setup();
    vi.spyOn(API, "getChatGPTSubscription").mockResolvedValue({
      configured: true,
      connected: true,
      email: "creator@example.com",
      models: [],
      models_unavailable: true,
    });
    const logout = vi.spyOn(API, "logoutChatGPTSubscription").mockResolvedValue({ revoked: false });

    render(<ChatGPTSubscriptionSection />);

    expect(await screen.findByRole("alert")).toHaveTextContent("暂时无法获取订阅模型");
    await user.click(screen.getByRole("button", { name: "断开 ChatGPT 连接" }));
    expect(logout).toHaveBeenCalledOnce();
    expect(await screen.findByRole("alert")).toHaveTextContent("OpenAI 尚未确认撤销授权");
    expect(screen.getByText("尚未连接 ChatGPT 账号")).toBeInTheDocument();
    expect(screen.queryByText("creator@example.com")).not.toBeInTheDocument();
  });
});
