import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { API } from "@/api";
import { InlineWarning } from "@/components/shared/InlineWarning";
import { Button } from "@/components/ui/button";
import type { ChatGPTSubscriptionStatus } from "@/types";

const SELF_HOSTED_GUIDE = "https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms";
const LOGIN_COMMAND = "uv run python -m scripts.chatgpt_subscription login --allow-background --transfer /secure/new-chatgpt-credentials.json";
const IMPORT_COMMAND = "uv run --no-sync python -m scripts.chatgpt_subscription import --allow-background /secure/chatgpt-credentials.json";

type LoadState =
  | { status: "loading" | "error" }
  | { status: "ready"; subscription: ChatGPTSubscriptionStatus };

export function ChatGPTSubscriptionSection() {
  const { t } = useTranslation(["dashboard", "common"]);
  const [load, setLoad] = useState<LoadState>({ status: "loading" });
  const [signingOut, setSigningOut] = useState(false);
  const [signOutNotice, setSignOutNotice] = useState<"failed" | "not-revoked" | null>(null);
  const request = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setLoad({ status: "loading" });
    setSignOutNotice(null);
    try {
      const subscription = await API.getChatGPTSubscription({ signal: controller.signal });
      if (!controller.signal.aborted) setLoad({ status: "ready", subscription });
    } catch {
      if (!controller.signal.aborted) setLoad({ status: "error" });
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 挂载时查询当前订阅授权
    void refresh();
    return () => request.current?.abort();
  }, [refresh]);

  async function signOut(subscription: ChatGPTSubscriptionStatus) {
    setSigningOut(true);
    setSignOutNotice(null);
    try {
      const { revoked } = await API.logoutChatGPTSubscription();
      setLoad({
        status: "ready",
        subscription: { configured: subscription.configured, connected: false, email: null, models: [] },
      });
      if (!revoked) setSignOutNotice("not-revoked");
    } catch {
      setSignOutNotice("failed");
    } finally {
      setSigningOut(false);
    }
  }

  const subscription = load.status === "ready" ? load.subscription : null;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-medium">{t("dashboard:chatgpt_subscription")}</h2>
        <Button variant="outline" size="sm" disabled={load.status === "loading" || signingOut} onClick={() => void refresh()}>
          {t("common:refresh")}
        </Button>
      </div>

      {load.status === "loading" && <p role="status" className="text-sm text-muted-foreground">{t("common:loading")}</p>}
      {load.status === "error" && <p role="alert" className="text-sm text-destructive">{t("dashboard:chatgpt_subscription_load_failed")}</p>}
      {signOutNotice === "failed" && <p role="alert" className="text-sm text-destructive">{t("dashboard:chatgpt_subscription_logout_failed")}</p>}
      {signOutNotice === "not-revoked" && <InlineWarning message={t("dashboard:chatgpt_subscription_not_revoked")} />}

      {subscription && (
        <div className="flex flex-col gap-3 rounded-lg border border-border bg-card p-4">
          {subscription.connected ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-sm font-medium">{t("dashboard:chatgpt_subscription_connected")}</p>
                  {subscription.email && <p className="wrap-break-word text-sm text-muted-foreground">{subscription.email}</p>}
                </div>
                <Button variant="outline" size="sm" disabled={signingOut} onClick={() => void signOut(subscription)}>
                  {t("dashboard:chatgpt_subscription_logout")}
                </Button>
              </div>
              <div className="flex flex-col gap-1">
                <h3 className="text-sm font-medium">{t("dashboard:chatgpt_subscription_models")}</h3>
                {subscription.models_unavailable ? (
                  <InlineWarning message={t("dashboard:chatgpt_subscription_models_unavailable")} />
                ) : subscription.models.length ? (
                  <ul className="flex list-disc flex-col gap-1 pl-5 text-sm">
                    {subscription.models.map(({ slug, display_name }) => (
                      <li key={slug} className="wrap-break-word">
                        {display_name}
                        {display_name !== slug && <span className="text-muted-foreground"> {slug}</span>}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-muted-foreground">{t("dashboard:chatgpt_subscription_no_models")}</p>
                )}
              </div>
            </>
          ) : (
            <p className="text-sm font-medium">{t("dashboard:chatgpt_subscription_disconnected")}</p>
          )}

          {!subscription.configured ? (
            <p className="text-sm text-muted-foreground">{t("dashboard:chatgpt_subscription_unconfigured")}</p>
          ) : !subscription.connected && (
            <div className="flex flex-col items-start gap-2 text-sm">
              <p className="text-muted-foreground">{t("dashboard:chatgpt_subscription_sign_in_steps")}</p>
              <ol className="flex w-full list-decimal flex-col gap-2 pl-5">
                <li>
                  <p className="text-muted-foreground">{t("dashboard:chatgpt_subscription_local_login")}</p>
                  <code translate="no" className="wrap-break-word block rounded-md bg-muted p-2 text-xs">{LOGIN_COMMAND}</code>
                </li>
                <li>
                  <p className="text-muted-foreground">{t("dashboard:chatgpt_subscription_server_import")}</p>
                  <code translate="no" className="wrap-break-word block rounded-md bg-muted p-2 text-xs">{IMPORT_COMMAND}</code>
                </li>
              </ol>
              <a href={SELF_HOSTED_GUIDE} target="_blank" rel="noreferrer" className="text-primary underline underline-offset-4">
                {t("dashboard:chatgpt_subscription_openai_guide")}
              </a>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
