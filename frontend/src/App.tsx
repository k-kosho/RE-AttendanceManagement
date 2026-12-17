import { useEffect, useState } from "react";
import { Link, Route, Routes } from "react-router-dom";

type ApiHealth = {
  status: string;
};

function FoundationHome() {
  const [health, setHealth] = useState<"checking" | "available" | "unavailable">("checking");

  useEffect(() => {
    const controller = new AbortController();

    fetch("/api/v1/health/", {
      credentials: "same-origin",
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) throw new Error("API request failed");
        return response.json() as Promise<ApiHealth>;
      })
      .then((result) => setHealth(result.status === "ok" ? "available" : "unavailable"))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setHealth("unavailable");
      });

    return () => controller.abort();
  }, []);

  const healthText = {
    checking: "Django APIへ接続しています…",
    available: "Django APIに接続しました",
    unavailable: "Django APIに接続できません。サーバーの起動状態を確認してください。",
  }[health];

  return (
    <main className="shell">
      <section className="panel" aria-labelledby="page-title">
        <p className="eyebrow">Frontend foundation</p>
        <h1 id="page-title">勤怠管理システム</h1>
        <p className="intro">React + TypeScriptの画面とDjango APIの接続基盤です。</p>
        <p className={`health health--${health}`} role="status" aria-live="polite">
          <span className="health__dot" aria-hidden="true" />
          {healthText}
        </p>
        <div className="notice">
          <h2>機能画面は段階移行中です</h2>
          <p>勤怠、請求書、管理機能の既存画面は引き続き利用できます。</p>
          <a href="/attendance/">既存の勤怠画面を開く</a>
        </div>
      </section>
    </main>
  );
}

function NotFound() {
  return (
    <main className="shell">
      <section className="panel">
        <h1>ページが見つかりません</h1>
        <Link to="/">React画面のトップへ戻る</Link>
      </section>
    </main>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<FoundationHome />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
