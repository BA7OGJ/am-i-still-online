import { useEffect, useMemo, useState } from "preact/hooks";

import { ApiError, createApi, type AdminApi, type AdminSession } from "./api";
import { clearToken, loadToken, saveToken } from "./session";
import { Dashboard } from "./views/Dashboard";
import { Devices } from "./views/Devices";
import { FieldsView } from "./views/FieldsView";
import { InterfaceView } from "./views/InterfaceView";
import { SettingsView } from "./views/SettingsView";
import { StatusRulesView } from "./views/StatusRulesView";

type Tab = "dashboard" | "devices" | "fields" | "status_rules" | "interface" | "settings";

const TABS: { id: Tab; label: string }[] = [
  { id: "dashboard", label: "总览" },
  { id: "devices", label: "设备" },
  { id: "fields", label: "键值" },
  { id: "status_rules", label: "状态文案" },
  { id: "interface", label: "界面" },
  { id: "settings", label: "设置" },
];

export function App() {
  const [token, setToken] = useState<string | null>(() => loadToken());
  const [session, setSession] = useState<AdminSession | null>(null);
  const [tab, setTab] = useState<Tab>("dashboard");
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [draftToken, setDraftToken] = useState("");

  const api: AdminApi | null = useMemo(
    () => (token === null ? null : createApi(token)),
    [token],
  );

  const logout = () => {
    clearToken();
    setToken(null);
    setSession(null);
    setError(null);
  };

  const refreshSession = async (instance: AdminApi) => {
    try {
      setSession(await instance.session());
      setError(null);
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) {
        logout();
        setError("Token 无效或已失效，请重新输入");
        return;
      }
      setError(cause instanceof Error ? cause.message : "无法连接服务端");
    }
  };

  useEffect(() => {
    if (api === null) return;
    void refreshSession(api);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api]);

  const submitToken = async () => {
    const candidate = draftToken.trim();
    if (candidate === "") return;
    setChecking(true);
    setError(null);
    try {
      const instance = createApi(candidate);
      const info = await instance.session();
      saveToken(candidate);
      setToken(candidate);
      setSession(info);
      setDraftToken("");
    } catch (cause) {
      setError(
        cause instanceof ApiError && cause.status === 401
          ? "Token 不正确"
          : cause instanceof Error
            ? cause.message
            : "登录失败",
      );
    } finally {
      setChecking(false);
    }
  };

  if (token === null || session === null) {
    return (
      <main class="adm-login">
        <section class="adm-card">
          <h1>管理台</h1>
          <p class="adm-hint">
            粘贴服务端环境变量 <code>PRESENCE_ADMIN_TOKEN</code> 的值。Token 只存在本标签页的
            sessionStorage，关闭即失效。
          </p>
          <input
            class="adm-input"
            type="password"
            placeholder="管理员 Token"
            value={draftToken}
            onInput={(event) => {
              setDraftToken((event.currentTarget as HTMLInputElement).value);
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter") void submitToken();
            }}
          />
          {error !== null ? <div class="adm-alert">{error}</div> : null}
          <button class="adm-btn" disabled={checking} onClick={() => void submitToken()}>
            {checking ? "校验中…" : "进入"}
          </button>
          <p class="adm-hint">
            公开页在 <a href="/">首页</a>。
          </p>
        </section>
      </main>
    );
  }

  const instance = api as AdminApi;

  return (
    <main class="adm-shell">
      <header class="adm-header">
        <div class="adm-brand">
          <strong>管理台</strong>
          <span class="adm-hint">
            {session.device_count} 台设备 · 阶段 {session.stage}
          </span>
        </div>
        <nav class="adm-tabs">
          {TABS.map((item) => (
            <button
              key={item.id}
              class={`adm-tab ${tab === item.id ? "on" : ""}`}
              onClick={() => {
                setTab(item.id);
              }}
            >
              {item.label}
            </button>
          ))}
        </nav>
        <button class="adm-btn adm-btn-ghost" onClick={logout}>
          退出
        </button>
      </header>

      {error !== null ? <div class="adm-alert">{error}</div> : null}

      {tab === "dashboard" ? (
        <Dashboard
          api={instance}
          session={session}
          onChanged={() => refreshSession(instance)}
        />
      ) : null}
      {tab === "devices" ? (
        <Devices api={instance} onChanged={() => refreshSession(instance)} />
      ) : null}
      {tab === "fields" ? (
        <FieldsView api={instance} onChanged={() => refreshSession(instance)} />
      ) : null}
      {tab === "status_rules" ? (
        <StatusRulesView api={instance} onChanged={() => refreshSession(instance)} />
      ) : null}
      {tab === "interface" ? (
        <InterfaceView api={instance} onChanged={() => refreshSession(instance)} />
      ) : null}
      {tab === "settings" ? (
        <SettingsView api={instance} onChanged={() => refreshSession(instance)} />
      ) : null}
    </main>
  );
}
