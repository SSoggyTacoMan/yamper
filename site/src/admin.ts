/**
 * The admin page: who is here, in which household, and who is kept out.
 *
 * It only shows email addresses, names of households and how many Yampers there are. There is
 * no way from here to a Yamper, what it knows, or what is said to it.
 */

import { cleanEmail, isAdmin } from "./auth";
import { cleanName, dropEmpty } from "./family";
import { type Data, now, randomId, Refused } from "./util";

interface House {
  id: string;
  name: string;
  yampers: number;
  people: string[];
}

export async function overview(env: Env): Promise<{ households: House[]; blocked: string[] }> {
  const [houses, people, blocked] = await env.DB.batch<Record<string, string | number>>([
    env.DB.prepare(
      `SELECT h.id, h.name, COUNT(y.id) AS yampers FROM households h
       LEFT JOIN yampers y ON y.household = h.id GROUP BY h.id ORDER BY h.created, h.rowid`,
    ),
    env.DB.prepare("SELECT email, household FROM people ORDER BY created, rowid"),
    env.DB.prepare("SELECT email FROM blocked ORDER BY created DESC"),
  ]);
  return {
    households: (houses?.results ?? []).map((house) => ({
      id: String(house.id),
      name: String(house.name),
      yampers: Number(house.yampers),
      people: (people?.results ?? []).filter((p) => p.household === house.id).map((p) => String(p.email)),
    })),
    blocked: (blocked?.results ?? []).map((row) => String(row.email)),
  };
}

async function household(env: Env, id: unknown): Promise<string> {
  const found = await env.DB.prepare("SELECT id FROM households WHERE id = ?").bind(String(id)).first<{ id: string }>();
  if (!found) throw new Refused("That household is gone.", 404);
  return found.id;
}

/** Close everything that someone still has open in the household they were in. */
async function close(env: Env, email: string): Promise<void> {
  const row = await env.DB.prepare("SELECT household FROM people WHERE email = ?")
    .bind(email)
    .first<{ household: string }>();
  if (row) await env.HOUSEHOLD.getByName(row.household).kick(email);
}

export async function change(env: Env, request: Data): Promise<void> {
  switch (request.do) {
    case "house":
      await env.DB.prepare("INSERT INTO households (id, name, created) VALUES (?, ?, ?)")
        .bind(randomId(), cleanName(request.name), now())
        .run();
      return;
    case "rename":
      await env.DB.prepare("UPDATE households SET name = ? WHERE id = ?")
        .bind(cleanName(request.name), await household(env, request.household))
        .run();
      return;
    case "drop": {
      const id = await household(env, request.household);
      if (!(await dropEmpty(env, id))) throw new Refused("Only an empty household can be removed.", 409);
      return;
    }
    case "let_in": {
      const email = cleanEmail(request.email);
      const id = await household(env, request.household);
      await close(env, email);
      // Who is in a household longest is its owner, so someone who moves starts at the back.
      await env.DB.batch([
        env.DB.prepare(
          `INSERT INTO people (email, household, created) VALUES (?1, ?2, ?3)
           ON CONFLICT (email) DO UPDATE SET household = ?2, created = CASE household WHEN ?2 THEN created ELSE ?3 END`,
        ).bind(email, id, now()),
        env.DB.prepare("DELETE FROM blocked WHERE email = ?").bind(email),
        env.DB.prepare("DELETE FROM invitations WHERE household = ? AND email = ?").bind(id, email),
      ]);
      return;
    }
    case "remove": {
      const email = cleanEmail(request.email);
      if (isAdmin(env, email)) throw new Refused("You can’t remove yourself.", 409);
      // Anyone can make an account, so removing someone also keeps the address out.
      await env.DB.batch([
        env.DB.prepare("INSERT OR IGNORE INTO blocked (email, created) VALUES (?, ?)").bind(email, now()),
        env.DB.prepare("DELETE FROM invitations WHERE email = ?1 OR invited_by = ?1").bind(email),
        env.DB.prepare("DELETE FROM sessions WHERE email = ?").bind(email),
        env.DB.prepare("DELETE FROM codes WHERE email = ?").bind(email),
      ]);
      await close(env, email);
      await env.DB.prepare("DELETE FROM people WHERE email = ?").bind(email).run();
      return;
    }
    case "unblock":
      await env.DB.prepare("DELETE FROM blocked WHERE email = ?").bind(cleanEmail(request.email)).run();
      return;
    default:
      throw new Refused("That is not possible.");
  }
}
