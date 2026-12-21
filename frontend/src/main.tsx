import { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Aperture,
  Clapperboard,
  BookUser,
  Images,
  ChartNoAxesColumn,
  Settings2,
  WandSparkles,
  CheckCircle2,
  TriangleAlert,
} from "lucide-react";
import "@fontsource-variable/inter";
import "./style.css";
import { api, Row, Person, Context, BatchSelection } from "./ui";
import Editor from "./Editor";
import Dataset from "./Dataset";
import Grader from "./Grader";
import { Drafter, Settings } from "./Other";
import Campaigns from "./Campaigns";

const pages = [Editor, Dataset, Grader, Drafter, Campaigns, Settings];
const icons = [
  BookUser,
  Images,
  ChartNoAxesColumn,
  WandSparkles,
  Clapperboard,
  Settings2,
];
const labels = [
  "Roster",
  "Datasets",
  "Grader",
  "Drafter",
  "Campaigns",
  "Settings",
];
function App() {
  const [page, setPage] = useState(0),
    [name, setName] = useState(""),
    [dirty, setDirty] = useState(false),
    [drafterMode, setDrafterMode] = useState<"single" | "batch">("single"),
    [batch, selectBatch] = useState<BatchSelection>({ id: "", character: "" }),
    [returnToBatch, setReturnToBatch] = useState(false),
    [initialRunId, setInitialRunId] = useState("");
  const [people, setPeople] = useState<Person[]>([]),
    [cfg, setCfg] = useState<Row>(),
    [health, setHealth] = useState<Row>(),
    [version, setVersion] = useState(0);
  const [notice, setNotice] = useState<Row>();
  const rosterRequest = useRef(0);
  const prevPeople = useRef<Person[]>([]);
  const refreshRoster = useCallback(async () => {
    const request = ++rosterRequest.current;
    const rows = await api<Person[]>("characters");
    if (request !== rosterRequest.current) return;
    const oldList = prevPeople.current;
    prevPeople.current = rows;
    setPeople(rows);
    setVersion(Date.now());
    setName((old) => {
      if (old && rows.some((x) => x.name === old)) return old;
      if (old && oldList.length) {
        const idx = oldList.findIndex((x) => x.name === old);
        if (idx !== -1) {
          const remaining = new Set(rows.map((x) => x.name));
          for (let i = idx + 1; i < oldList.length; i++) {
            if (remaining.has(oldList[i].name)) return oldList[i].name;
          }
          for (let i = idx - 1; i >= 0; i--) {
            if (remaining.has(oldList[i].name)) return oldList[i].name;
          }
        }
      }
      return rows.find((x) => x.name === "Elena")?.name || rows[0]?.name || "";
    });
  }, []);
  async function refresh() {
    const [c, h] = await Promise.all([
      api("system/config"),
      api("system/health"),
      refreshRoster(),
    ]);
    setCfg(c);
    setHealth(h);
  }
  useEffect(() => {
    let timer = 0;
    function show(detail: Row) {
      setNotice(detail);
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setNotice(undefined), 5500);
    }
    function toast(e: Event) {
      show((e as CustomEvent).detail);
    }
    function error(e: PromiseRejectionEvent) {
      show({ message: e.reason?.message || String(e.reason), error: true });
    }
    window.addEventListener("notice", toast);
    window.addEventListener("unhandledrejection", error);
    refresh();
    const poll = setInterval(() => api("system/health").then(setHealth), 20000);
    return () => {
      clearInterval(poll);
      window.removeEventListener("notice", toast);
      window.removeEventListener("unhandledrejection", error);
    };
  }, []);
  useEffect(() => {
    window.onbeforeunload = dirty
      ? (e) => {
          e.preventDefault();
          e.returnValue = true;
        }
      : null;
  }, [dirty]);
  function leave() {
    if (dirty && !confirm("Discard unsaved changes?")) return false;
    setDirty(false);
    return true;
  }
  function go(i: number) {
    if (page !== i && leave()) {
      setNotice(undefined);
      setReturnToBatch(false);
      setInitialRunId("");
      setPage(i);
    }
  }
  function select(n: string) {
    if (name !== n && leave()) setName(n);
  }
  function openFromBatch(targetPage: number, character: string, runId = "") {
    if (!leave()) return;
    setNotice(undefined);
    setDrafterMode("batch");
    setReturnToBatch(true);
    setInitialRunId(runId);
    setName(character);
    setPage(targetPage);
  }
  function backToBatch() {
    if (!leave()) return;
    setNotice(undefined);
    setDrafterMode("batch");
    setReturnToBatch(false);
    setInitialRunId("");
    setPage(3);
  }
  const View = pages[page];
  const ctx: Context | undefined =
    cfg && health
      ? {
          people,
          person: people.find((p) => p.name === name),
          name,
          select,
          refresh,
          refreshRoster,
          cfg,
          health,
          version,
          go,
          dirty: setDirty,
          isDirty: dirty,
          leave,
          drafterMode,
          setDrafterMode: (mode) => {
            if (mode !== drafterMode && leave()) setDrafterMode(mode);
          },
          batch,
          selectBatch,
          returnToBatch,
          initialRunId,
          openFromBatch,
          backToBatch,
        }
      : undefined;
  return (
    <>
      <header>
        <div className="brand">
          <Aperture />
          Character Studio
        </div>
        <nav>
          {labels.map((label, i) => {
            const Icon = icons[i];
            return (
              <button
                className={page === i ? "active" : ""}
                key={label}
                onClick={() => go(i)}
              >
                <Icon />
                {label}
              </button>
            );
          })}
        </nav>
        <div className="status">
          <i className={health?.comfy.online ? "online" : ""} />
          {cfg?.mock
            ? "Mock mode"
            : health?.comfy.online
              ? "ComfyUI online"
              : "ComfyUI offline"}
        </div>
      </header>
      {ctx ? (
        <View
          key={
            page + ":" + (page === 3 ? drafterMode : page === 0 ? "editor" : name)
          }
          ctx={ctx}
        />
      ) : (
        <p className="empty">Connecting to studio…</p>
      )}
      {notice && (
        <div role="status" className={"toast " + (notice.error ? "error" : "")}>
          {notice.error ? <TriangleAlert /> : <CheckCircle2 />}
          {notice.message}
        </div>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
