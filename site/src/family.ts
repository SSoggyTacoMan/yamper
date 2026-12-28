/**
 * What people do with their own household: its name, who is in it, and joining another one.
 *
 * The owner is the one who has been in it longest. Nobody is ever moved into a household by
 * someone they do not know: an invitation waits until the person says yes. No mail is sent for
 * it, so this cannot be used to bother strangers.
 */

import { cleanEmail, type Person } from "./auth";
import { type Data, limit, now, randomId, Refused } from "./util";

const PEOPLE = 20;
const YAMPERS = 10;
const INVITATIONS = 20;

export interface Invitation {
  id: string;
  name: string;
  from: string;
}

export interface Family {
  name: string;
  owner: boolean;
  people: { email: string; owner: boolean }[];
  invited: string[];
  invitations: Invitation[];
}

export function cleanName(value: unknown): string {
  const text = typeof value === "string" ? value.trim().slice(0, 40) : "";
  if (!text) throw new Refused("Give the household a name.");
  return text;
}

/** Who asked this person to join them? */
export async function invitations(env: Env, email: string): Promise<Invitation[]> {
  const { results } = await env.DB.prepare(
    `SELECT h.id, h.name, i.invited_by AS "from" FROM invitations i JOIN households h ON h.id = i.household
     WHERE i.email = ? ORDER BY i.created DESC LIMIT 20`,
  )
    .bind(email)
    .all<Invitation & Record<string, unknown>>();
  return results.map(({ id, name, from }) => ({ id, name, from }));
}

async function members(env: Env, household: string): Promise<string[]> {
  const { results } = await env.DB.prepare("SELECT email FROM people WHERE household = ? ORDER BY created, rowid")
    .bind(household)
    .all<{ email: string }>();
  return results.map(({ email }) => email);
}

export async function family(env: Env, person: Person): Promise<Family> {
  const [house, people, invited, mine] = await Promise.all([
    env.DB.prepare("SELECT name FROM households WHERE id = ?").bind(person.household).first<{ name: string }>(),
    members(env, person.household),
    env.DB.prepare("SELECT email FROM invitations WHERE household = ? ORDER BY created").bind(person.household).all<{ email: string }>(),
    invitations(env, person.email),
  ]);
  return {
    name: house?.name ?? "",
    owner: people[0] === person.email,
    people: people.map((email, i) => ({ email, owner: i === 0 })),
    invited: invited.results.map(({ email }) => email),
    invitations: mine,
  };
}

/** The first time that someone comes in, they get a household of their own. */
export async function settle(env: Env, email: string): Promise<void> {
  const id = randomId();
  // One batch is one transaction, so logging in twice at the same moment makes one household.
  await env.DB.batch([
    env.DB.prepare(
      "INSERT INTO households (id, name, created) SELECT ?1, 'Home', ?2 WHERE NOT EXISTS (SELECT 1 FROM people WHERE email = ?3)",
    ).bind(id, now(), email),
    env.DB.prepare(
      "INSERT INTO people (email, household, created) SELECT ?3, ?1, ?2 WHERE NOT EXISTS (SELECT 1 FROM people WHERE email = ?3)",
    ).bind(id, now(), email),
  ]);
}

/** Removes a household that has nobody and nothing in it. Says whether it did. */
export async function dropEmpty(env: Env, id: string): Promise<boolean> {
  const gone = await env.DB.prepare(
    `DELETE FROM households WHERE id = ?1
     AND NOT EXISTS (SELECT 1 FROM people WHERE household = ?1)
     AND NOT EXISTS (SELECT 1 FROM yampers WHERE household = ?1)`,
  )
    .bind(id)
    .run();
  if (!gone.meta.changes) return false;
  await env.HOUSEHOLD.getByName(id).erase();
  return true;
}

/** Someone goes from a household with others in it to a new one of their own. */
async function moveOut(env: Env, email: string, from: string): Promise<boolean> {
  const id = randomId();
  const [, moved] = await env.DB.batch([
    env.DB.prepare("INSERT INTO households (id, name, created) VALUES (?, 'Home', ?)").bind(id, now()),
    env.DB.prepare(
      `UPDATE people SET household = ?1, created = ?2 WHERE email = ?3 AND household = ?4
       AND EXISTS (SELECT 1 FROM people WHERE household = ?4 AND email <> ?3)`,
    ).bind(id, now(), email, from),
  ]);
  if (!moved?.meta.changes) {
    await dropEmpty(env, id);
    return false;
  }
  await env.HOUSEHOLD.getByName(from).kick(email);
  return true;
}

async function join(env: Env, person: Person, to: string): Promise<void> {
  // Everything that has to be true is in the question itself, so nothing can change in between.
  const moved = await env.DB.prepare(
    `UPDATE people SET household = ?1, created = ?2 WHERE email = ?3 AND household = ?4 AND ?1 <> ?4
     AND EXISTS (SELECT 1 FROM invitations WHERE household = ?1 AND email = ?3)
     AND (SELECT COUNT(*) FROM people WHERE household = ?1) < ?5
     AND (NOT EXISTS (SELECT 1 FROM yampers WHERE household = ?4)
          OR EXISTS (SELECT 1 FROM people WHERE household = ?4 AND email <> ?3))`,
  )
    .bind(to, now(), person.email, person.household, PEOPLE)
    .run();
  if (!moved.meta.changes) {
    if (!(await invitations(env, person.email)).some(({ id }) => id === to)) {
      throw new Refused("That invitation is gone.", 404);
    }
    if ((await members(env, to)).length >= PEOPLE) throw new Refused("That household is full.", 409);
    throw new Refused("Your Yampers would stay behind with nobody. Give them away first, or invite the others to your household.", 409);
  }
  await env.DB.prepare("DELETE FROM invitations WHERE household = ? AND email = ?").bind(to, person.email).run();
  await env.HOUSEHOLD.getByName(person.household).kick(person.email);
  await dropEmpty(env, person.household);
}

async function invite(env: Env, person: Person, address: unknown): Promise<void> {
  const email = cleanEmail(address);
  await limit(env.DB, `invite:${person.household}`, INVITATIONS, 86_400, "That’s enough invitations for today.");
  const people = await members(env, person.household);
  if (people.includes(email)) throw new Refused("They are already here.", 409);
  if (people.length >= PEOPLE) throw new Refused("Your household is full.", 409);
  // The same answer for everyone: it does not tell whether someone has an account.
  await env.DB.prepare(
    `INSERT INTO invitations (household, email, invited_by, created) SELECT ?1, ?2, ?3, ?4
     WHERE (SELECT COUNT(*) FROM invitations WHERE household = ?1) < ?5 ON CONFLICT DO NOTHING`,
  )
    .bind(person.household, email, person.email, now(), INVITATIONS)
    .run();
}

export async function changeFamily(env: Env, person: Person, request: Data): Promise<void> {
  await limit(env.DB, `family:${person.email}`, 60, 3600, "That’s a lot of changes. Wait an hour and try again.");
  switch (request.do) {
    case "join":
      return join(env, person, String(request.household));
    case "decline":
      await env.DB.prepare("DELETE FROM invitations WHERE household = ? AND email = ?")
        .bind(String(request.household), person.email)
        .run();
      return;
    case "leave":
      if (!(await moveOut(env, person.email, person.household))) throw new Refused("You’re the only one here.", 409);
      return;
  }
  if ((await members(env, person.household))[0] !== person.email) {
    throw new Refused("Only the owner of this household can do that.", 403);
  }
  switch (request.do) {
    case "rename":
      await env.DB.prepare("UPDATE households SET name = ? WHERE id = ?").bind(cleanName(request.name), person.household).run();
      return;
    case "invite":
      return invite(env, person, request.email);
    case "uninvite":
      await env.DB.prepare("DELETE FROM invitations WHERE household = ? AND email = ?")
        .bind(person.household, cleanEmail(request.email))
        .run();
      return;
    case "remove": {
      const email = cleanEmail(request.email);
      if (email === person.email) throw new Refused("You can’t remove yourself.", 409);
      if (!(await moveOut(env, email, person.household))) throw new Refused("They are not here any more.", 404);
      return;
    }
    default:
      throw new Refused("That is not possible.");
  }
}

const yampers = async (env: Env, household: string) =>
  (await env.DB.prepare("SELECT COUNT(*) AS n FROM yampers WHERE household = ?").bind(household).first<{ n: number }>())?.n ?? 0;

/** Apps cost the one who runs this website, so they are only for people who have a Yamper. */
export async function needsYamper(env: Env, household: string): Promise<void> {
  if (!(await yampers(env, household))) throw new Refused("Connect your Yamper first.", 409);
}

export async function needsRoom(env: Env, household: string): Promise<void> {
  if ((await yampers(env, household)) >= YAMPERS) throw new Refused(`A household can have ${YAMPERS} Yampers.`, 409);
}
