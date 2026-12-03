// Shared page state: the session list from the server and how swings are named, numbered by day and linked.
import { api } from "./api.js";
import { setRecDot } from "../ui/shell.js";
import { shortDay } from "./fmt.js";

// ------------------------------------------------------------------ state
const S = {
  sessions: [],
  all: [],                 // every swing in time order (/api/swings), with day + day_n
  byKey: new Map(),        // "session:swing" -> swing from S.all
  openDays: new Set(),     // days expanded in the sidebar
  profiles: new Map(),
  cleanup: [],
  rec: { since: 0, polling: false, status: null, log: [], onEvent: null },
};

// ------------------------------------------------------------------ swing names
// A day's swings are numbered 1, 2, 3… in time order across every session that day (USB unplugs split
// a day into several sessions, each restarting at swing 1). "Nov 11 · Swing 7" is the 7th swing that
// day, so it lines up with the 7th clip on the phone, and the time of day matches the clip's time.
const skey = (session, swing) => session + ":" + swing;
const info = (session, swing) => S.byKey.get(skey(session, swing)) || null;

function swingName(session, swing) { const x = info(session, swing); return x ? `Swing ${x.day_n}` : `Swing ${swing}`; }
function swingFull(session, swing) { const x = info(session, swing); return x ? `${shortDay(x.day)} · Swing ${x.day_n}` : `${session} #${swing}`; }

const swingHref = (session, swing) => `#/s/${session}/${swing}`;
const dayHref = (day) => `#/d/${day}`;
const dayOfSession = (x) => (x.start || x.name).slice(0, 10);

/** Reloads the session and swing lists (S.sessions, S.all) and the recording indicator. */
async function refreshSessions() {
  const [r, sw] = await Promise.all([api("/api/sessions"), api("/api/swings")]);
  S.sessions = r.sessions;
  // dry runs (a synthetic swing through the v2 board, 'S') aren't swings: Player pages leave them out
  S.dry = (sw.swings || []).filter((x) => x.dry_run);
  S.all = (sw.swings || []).filter((x) => !x.dry_run);
  // an older server.py doesn't send day / day_n: number them here the same way
  let day = null, n = 0;
  for (const x of S.all) {
    if (x.day_n) continue;
    x.day = (x.time || x.session).slice(0, 10);
    n = x.day === day ? n + 1 : 1;
    day = x.day;
    x.day_n = n;
  }
  S.byKey = new Map(S.all.map((x) => [skey(x.session, x.swing), x]));
  setRecDot(r.recording);
}

export { S, dayHref, dayOfSession, info, refreshSessions, skey, swingFull, swingHref, swingName };
