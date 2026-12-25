import {
  ButtonItem,
  ConfirmModal,
  DialogButton,
  DropdownItem,
  Focusable,
  ModalRoot,
  PanelSection,
  PanelSectionRow,
  ProgressBar,
  Router,
  TextField,
  ToggleField,
  showModal,
  staticClasses,
} from "@decky/ui";
import { addEventListener, callable, definePlugin, removeEventListener, toaster } from "@decky/api";
import { useEffect, useState, type Ref } from "react";
import { cleanCode, SIX, type Rule } from "./code";
import { captures, withCapture } from "./capture";
import { rowIcon } from "./icons";
import { ICON_PATHS } from "./iconPaths";

// Luch's icons in the colour of the text (src/icons.ts): the Quick Access tab shows Luch's tray mark, as every
// platform's tray and menu bar.
const Icon = ({ id, size = "1em", at }: { id: string; size?: string; at?: Ref<SVGSVGElement> }) => (
  <svg ref={at} width={size} height={size} viewBox="0 0 16 16" fill="currentColor" style={{ flexShrink: 0 }}>
    {(ICON_PATHS[id] ?? []).map(([d, a], i) => (
      <path key={i} d={d} fillOpacity={a < 1 ? a : undefined} />
    ))}
  </svg>
);

// Decky's list of plugins shows the name in plugin.json, which is also the plugin's key there (its calls, order, hiding)
// and so one for all languages. In a language with a name of its own (Луч) the row's text, next to our icon, says that.
const KEY = "Luch Streaming";
const nameRow = (icon: SVGSVGElement | null) => {
  const label = icon?.nextElementSibling;
  if (label?.textContent === KEY && t("appName") !== "Luch") label.textContent = t("appName");
};
const LuchIcon = () => <Icon id="tray-idle" at={nameRow} />;

type Receiver = {
  id: string;
  name: string;
  model: string;
  connected: boolean;
  mirroring: boolean;
  source: string;
  size: string;
  codec: string;
  ways: string[]; // the kinds of ways the screen may go there, luchd's best first
  way: string; // "auto" or one of them
  input?: "ask" | "always" | null; // may it control this Deck; null: not over this way
};

// luchd's open question whether a device may control this Deck; {} when there is none
type Question = { question?: number; name?: string; devices?: string[] };

type Install = { running: boolean; done: boolean; stage: number; text: string; error: string };

type State = {
  up: boolean;
  installed?: boolean;
  install?: Install;
  error?: string;
  receivers: Receiver[];
  sources?: string[];
  sizes?: string[];
  local_audio?: boolean;
  dim_screen?: boolean;
  // this panel and the fast-mode helper are older than the Luch Flatpak: "updating" (the self-heal brings them) or
  // "reinstall" (only the Install Luch shortcut can)
  decky_old?: "" | "updating" | "reinstall";
  // the Vulkan layer that takes a game's frames from the game itself is there
  game_frames?: boolean;
};

const oldText = (old?: string) => (old === "reinstall" ? t("deckyOldReinstall") : t("deckyOldUpdating"));

const state = callable<[], State>("state");
const choose = callable<[string, string, string], void>("choose");
type Started = { pair?: boolean; error?: string; rule?: Rule; decky_old?: string };
const start = callable<[string, string, string], Started>("start");
const pair = callable<[string, string, string, string, boolean], Started>("pair");
const stop = callable<[string], void>("stop");
const chooseCodec = callable<[string, string], void>("choose_codec");
const chooseWay = callable<[string, string], void>("choose_way");
const inputQuestion = callable<[], Question>("input_question");
const answerInput = callable<[number, string], boolean>("answer_input");
const setInput = callable<[string, boolean], void>("set_input");
const setLocalAudio = callable<[boolean], void>("set_local_audio");
const setDimScreen = callable<[boolean], void>("set_dim_screen");
const installLuch = callable<[], void>("install_luch");
const startService = callable<[], boolean>("start_service");

import { lang, t } from "./i18n";
import { qrFor, qrPath } from "./qr";

const srcTitle = (v: string) => t(v);

// The ways' names are the makers' own, the same in every language; Luch's is the app's.
const WAYS: Record<string, string> = { cast: "Google Cast", miracast: "Miracast", airplay: "AirPlay", dlna: "DLNA" };
const wayTitle = (kind: string) => (kind === "luch" ? t("appName") : WAYS[kind] ?? kind);
// The way the next show takes: the chosen one while it is there, else luchd's best.
const wayNow = (r: Receiver) => (r.ways.includes(r.way) ? r.way : r.ways[0]);

// A row of text with air around it (the panel packs its rows tightly).
const Gap = ({ children, below = 10, size, dim }: { children: any; below?: number; size?: number; dim?: boolean }) => (
  <PanelSectionRow>
    <div style={{ paddingBottom: below, fontSize: size, opacity: dim ? 0.7 : 1 }}>{children}</div>
  </PanelSectionRow>
);

// 1920x1080 -> 1080p
const short = (size: string) => (/^\d+x(\d+)$/.exec(size) ? `${/^\d+x(\d+)$/.exec(size)![1]}p` : size);

// The first show to a receiver: it shows a code, typed here (Steam's keyboard comes up in the field). A Luch receiver's
// has six digits, an AirPlay TV's as many as the TV makes (an LG shows 4); an AirPlay device may ask for its password.
// Sent on Pair only, never by itself at some length: a TV locks out after wrong tries. Then both know each other.
function PairModal({ r, rule: first, closeModal, done }: {
  r: Receiver; rule?: Rule; closeModal?: () => void; done: () => void;
}) {
  const [rule, setRule] = useState<Rule>(first ?? SIX);
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const taken = cleanCode(code, rule);
  const submit = async () => {
    if (taken === null) return;
    setBusy(true);
    setErr("");
    let res: Started;
    try {
      res = await pair(r.id, taken, r.source, r.size, rule.password);
    } catch {
      res = { error: "call" };
    }
    setBusy(false);
    if (res?.error) {
      if (res.rule) setRule(res.rule);
      setCode("");
      setErr(res.pair ? t("pairWrong") : res.error === "call" ? t("pairFailed") : res.error!);
      return;
    }
    closeModal?.();
    done();
  };
  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal}>
      <div style={{ fontWeight: 600, fontSize: 18, marginBottom: 8 }}>{t("pairTitle").replace("%s", r.name)}</div>
      <div style={{ marginBottom: 14, opacity: 0.8 }}>
        {t(rule.password ? "pairTextPassword" : rule.min === 6 && rule.max === 6 ? "pairText" : "pairTextTv")}
      </div>
      <TextField
        label={rule.password ? t("pairPassword")
          : rule.min === rule.max || rule.hint ? t("pairDigits").replace("%d", String(rule.hint ?? rule.min))
          : t("pairCodeTv")}
        value={code}
        bIsPassword={rule.password}
        mustBeNumeric={!rule.password && rule.min === rule.max}
        onChange={(e) => setCode(e.target.value)}
      />
      {err && <div style={{ color: "#ff9a7a", marginTop: 10 }}>{err}</div>}
      <Focusable style={{ display: "flex", gap: 8, marginTop: 16 }} flow-children="horizontal">
        <DialogButton disabled={busy || taken === null} onClick={submit}>
          {busy ? t("pairing") : t("pairBtn")}
        </DialogButton>
        <DialogButton onClick={closeModal}>{t("cancel")}</DialogButton>
      </Focusable>
    </ModalRoot>
  );
}

// A device's keys and mouse want to control this Deck: Game Mode shows no notifications, so Luch asks here, in a window
// like the code's. The way out (B, and what is focused first) is "no": a button meant for a game allows nothing.
let asked: { n: number; close: () => void } | null = null;

function AskModal({ q, closeModal }: { q: Question; closeModal?: () => void }) {
  const say = (answer: string) => {
    closeModal?.();
    answerInput(q.question!, answer).then((ok) => {
      if (!ok && answer !== "no") toaster.toast({ title: q.name!, body: t("askLate") });
    });
  };
  return (
    <ModalRoot closeModal={closeModal} onCancel={() => say("no")}>
      <div style={{ fontWeight: 600, fontSize: 18, marginBottom: 8 }}>{t("askTitle").replace("%s", q.name!)}</div>
      <div style={{ marginBottom: 14, opacity: 0.8 }}>{t("askText")}</div>
      <Focusable style={{ display: "flex", gap: 8, marginTop: 16 }} flow-children="horizontal">
        <DialogButton {...{ autoFocus: true }} onClick={() => say("no")}>{t("askNo")}</DialogButton>
        <DialogButton onClick={() => say("once")}>{t("askOnce")}</DialogButton>
        <DialogButton onClick={() => say("always")}>{t("askAlways")}</DialogButton>
      </Focusable>
    </ModalRoot>
  );
}

// The window is Steam's: over a game it is seen once the Steam button is pressed, which the toast says.
function onQuestion(q: Question) {
  if (asked && asked.n !== q.question) {
    asked.close();
    asked = null;
  }
  if (!q.question || asked) return;
  const m = showModal(<AskModal q={q} />);
  asked = { n: q.question, close: () => m.Close() };
  if (Router.MainRunningApp) toaster.toast({ title: t("askTitle").replace("%s", q.name!), body: t("askToast"), duration: 10000 });
}

// The game on the screen, its launch options by Steam's own interface: no keyboard needed for Luch's layer.
declare const SteamClient: any;

function GameFrames() {
  const game = Router.MainRunningApp;
  const id = Number(game?.appid ?? 0);
  const [options, setOptions] = useState<string | null>(null);
  const [changed, setChanged] = useState(false);
  useEffect(() => {
    setOptions(null);
    setChanged(false);
    if (!id) return;
    const h = SteamClient.Apps.RegisterForAppDetails(id, (d: any) => setOptions(d?.strLaunchOptions ?? ""));
    return () => h.unregister();
  }, [id]);
  if (!id || options === null) return null;
  return (
    <PanelSection title={game!.display_name}>
      <PanelSectionRow>
        <ToggleField
          label={t("gameFrames")}
          description={t(changed ? "gameFramesRestart" : "gameFramesText")}
          checked={captures(options)}
          onChange={(on) => {
            const next = withCapture(options, on);
            SteamClient.Apps.SetAppLaunchOptions(id, next);
            setOptions(next);
            setChanged(true);
          }}
        />
      </PanelSectionRow>
    </PanelSection>
  );
}

function Content() {
  const [s, setS] = useState<State>({ up: false, receivers: [] });
  // luchd takes a few seconds after a start or an install: a loading bar first, the hint only when it does not come up
  const [downFor, setDownFor] = useState(0);
  // the mode, codec and size of a receiver are folded away until its arrow is pressed
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [qrOpen, setQrOpen] = useState(false);

  // a failed call counts as "down" too, so that the start timer (and the Start button after it) still runs
  const refresh = async () => {
    try {
      setS(await state());
    } catch {
      setS({ up: false, receivers: [] });
    }
  };
  // A show, or the pairing a receiver asks for before its first one.
  const begin = async (r: Receiver) => {
    const res = await start(r.id, r.source, r.size);
    if (res?.pair) showModal(<PairModal r={r} rule={res.rule} done={refresh} />);
    else if (res?.decky_old) toaster.toast({ title: r.name, body: oldText(res.decky_old) });
    else if (res?.error) toaster.toast({ title: r.name, body: res.error });
    refresh();
  };
  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 2000);
    return () => clearInterval(t);
  }, []);
  useEffect(() => {
    setDownFor((d) => (s.up ? 0 : d + 2));
  }, [s]);

  if (!s.up && s.installed === false) {
    const i = s.install;
    const pct = i?.stage === 1 && parseInt(i.text) ? parseInt(i.text) / 4 : 0;
    return (
      <PanelSection title={t("installTitle")}>
        <Gap size={12} dim>{t("tagline")}</Gap>
        <Gap below={16}>{t("installText")}</Gap>
        {i?.running && (
          <>
            <Gap below={8}>{`${i.stage}/4 · ${t("stage" + i.stage)} ${i.text}`}</Gap>
            <Gap below={16}>
              <ProgressBar nProgress={i.stage > 1 ? (i.stage - 1) * 25 + pct : pct} />
            </Gap>
          </>
        )}
        {i?.error && <Gap below={16}>{t("installFailed") + (i.error === "download" ? t("errDownload") : i.error)}</Gap>}
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={!!i?.running} onClick={() => installLuch().then(refresh)}>
            {i?.running ? t("installing") : t("installBtn")}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    );
  }

  if (!s.up) {
    return (
      <PanelSection title={t("appName")}>
        {downFor < 30 ? (
          <>
            <Gap below={10}>{t("starting")}</Gap>
            <Gap below={10}>
              <ProgressBar indeterminate nProgress={0} />
            </Gap>
          </>
        ) : (
          <>
            <Gap below={12}>{t("notRunning")}</Gap>
            <PanelSectionRow>
              <ButtonItem layout="below" onClick={() => startService().then(refresh)}>
                {t("startBtn")}
              </ButtonItem>
            </PanelSectionRow>
          </>
        )}
      </PanelSection>
    );
  }

  return (
    <>
      <PanelSection title={t("receivers")}>
        {s.decky_old && <Gap below={12} size={12}>{oldText(s.decky_old)}</Gap>}
        {s.receivers.length === 0 && <Gap>{t("none")}</Gap>}
        {s.receivers.map((r) => (
          <div key={r.id} style={{ paddingBottom: 14 }}>
            <PanelSectionRow>
              <Focusable style={{ display: "flex", gap: "8px", alignItems: "stretch" }} flow-children="horizontal">
                <DialogButton
                  style={{ flex: 1, minWidth: 0, textAlign: "left", padding: "10px 14px" }}
                  onClick={async () => {
                    if (r.mirroring) {
                      await stop(r.id);
                      refresh();
                      return;
                    }
                    // Another show is running: ask what to do with it first.
                    const others = s.receivers.filter((x) => x.mirroring && x.id !== r.id);
                    if (others.length === 0) {
                      await begin(r);
                      return;
                    }
                    showModal(
                      <ConfirmModal
                        strTitle={t("busyTitle")}
                        strDescription={t("busyText").replace("%s", others.map((x) => x.name).join(", "))}
                        strOKButtonText={t("stopAndStart")}
                        strMiddleButtonText={t("both")}
                        strCancelButtonText={t("cancel")}
                        onOK={async () => {
                          for (const o of others) await stop(o.id);
                          await begin(r);
                        }}
                        onMiddleButton={() => begin(r)}
                      />,
                    );
                  }}
                >
                  <div style={{ fontWeight: 600, display: "flex", alignItems: "center", gap: 8 }}>
                    <Icon id={rowIcon({ name: r.name, model: r.model, showing: r.mirroring })} size="16px" />
                    <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{r.name}</span>
                  </div>
                  <div style={{ fontSize: "12px", opacity: 0.7, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", marginTop: 2 }}>
                    {r.mirroring ? t("mirroring") : `${wayNow(r) ? wayTitle(wayNow(r)) + " · " : ""}${srcTitle(r.source)} · ${short(r.size)}`}
                  </div>
                </DialogButton>
                <DialogButton
                  style={{ width: "44px", minWidth: "44px", padding: "0", height: "auto" }}
                  onClick={() => setOpen((o) => ({ ...o, [r.id]: !o[r.id] }))}
                >
                  {open[r.id] ? "▴" : "▾"}
                </DialogButton>
              </Focusable>
            </PanelSectionRow>
            {open[r.id] && (
              <>
            {r.ways.length > 1 && (
              <PanelSectionRow>
                <DropdownItem
                  label={t("way")}
                  description={wayNow(r) === "luch" ? undefined : t("waySlower")}
                  rgOptions={[
                    { data: "auto", label: t("wayAuto").replace("%s", wayTitle(r.ways[0])) },
                    ...r.ways.map((v) => ({ data: v, label: wayTitle(v) })),
                  ]}
                  selectedOption={r.ways.includes(r.way) ? r.way : "auto"}
                  onChange={async (o) => {
                    await chooseWay(r.id, o.data);
                    refresh();
                  }}
                />
              </PanelSectionRow>
            )}
            {r.input && (
              <PanelSectionRow>
                <ToggleField
                  label={t("control")}
                  description={t("controlText")}
                  checked={r.input === "always"}
                  onChange={async (on) => {
                    await setInput(r.id, on);
                    refresh();
                  }}
                />
              </PanelSectionRow>
            )}
            <PanelSectionRow>
              <DropdownItem
                label={t("mode")}
                rgOptions={(s.sources ?? []).map((v) => ({ data: v, label: srcTitle(v) }))}
                selectedOption={r.source}
                onChange={async (o) => {
                  await choose(r.id, o.data, r.size);
                  refresh();
                }}
              />
            </PanelSectionRow>
            <PanelSectionRow>
              <DropdownItem
                label={t("codec")}
                rgOptions={[
                  { data: "auto", label: t("codecAuto") },
                  { data: "hevc", label: "HEVC (H.265)" },
                  { data: "avc", label: "H.264" },
                ]}
                selectedOption={r.codec ?? "auto"}
                onChange={async (o) => {
                  await chooseCodec(r.id, o.data);
                  refresh();
                }}
              />
            </PanelSectionRow>
            <PanelSectionRow>
              <DropdownItem
                label={t("size")}
                rgOptions={(s.sizes ?? []).map((v) => ({ data: v, label: v.replace("x", "×") }))}
                selectedOption={r.size}
                onChange={async (o) => {
                  await choose(r.id, r.source, o.data);
                  refresh();
                }}
              />
            </PanelSectionRow>
              </>
            )}
          </div>
        ))}
        <PanelSectionRow>
          <DialogButton
            style={{ width: "100%", textAlign: "left", padding: "10px 14px", display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}
            onClick={() => setQrOpen((o) => !o)}
          >
            <span style={{ fontSize: "13px" }}>{t("getReceiver")}</span>
            <span>{qrOpen ? "▴" : "▾"}</span>
          </DialogButton>
        </PanelSectionRow>
        {qrOpen && (
          <>
            <Gap below={10} size={12} dim>{t("getReceiverText")}</Gap>
            <PanelSectionRow>
              <div style={{ display: "flex", justifyContent: "center", paddingBottom: 6 }}>
                <svg
                  width="124"
                  height="124"
                  viewBox="-4 -4 41 41"
                  shapeRendering="crispEdges"
                  style={{ background: "#fff", borderRadius: 6 }}
                >
                  <path d={qrPath(qrFor(lang).rows)} fill="#000" />
                </svg>
              </div>
            </PanelSectionRow>
            <Gap below={4} size={11} dim>{qrFor(lang).url.replace("https://", "")}</Gap>
          </>
        )}
      </PanelSection>
      {s.game_frames && <GameFrames />}
      <PanelSection title={t("sound")}>
        <PanelSectionRow>
          <ToggleField
            label={t("alsoHere")}
            description={t("alsoHereOff")}
            checked={s.local_audio ?? true}
            onChange={async (on) => {
              await setLocalAudio(on);
              refresh();
            }}
          />
        </PanelSectionRow>
      </PanelSection>
      <PanelSection title={t("screen")}>
        <PanelSectionRow>
          <ToggleField
            label={t("dim")}
            description={t("dimOff")}
            checked={s.dim_screen ?? false}
            onChange={async (on) => {
              await setDimScreen(on);
              refresh();
            }}
          />
        </PanelSectionRow>
      </PanelSection>
    </>
  );
}

export default definePlugin(() => {
  addEventListener<[Question]>("input_question", onQuestion);
  inputQuestion().then(onQuestion).catch(() => {});
  return {
    name: t("appName"),
    titleView: <div className={staticClasses.Title}>{t("appName")}</div>,
    content: <Content />,
    icon: <LuchIcon />,
    onDismount() {
      removeEventListener<[Question]>("input_question", onQuestion);
      onQuestion({});
    },
  };
});
