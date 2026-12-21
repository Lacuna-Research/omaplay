// Run: node tests/i18n.test.mjs (node --test tests/ runs it too)
// Checks every catalog in i18n/ against en.json and Omarchy's own language
// list and plural rules (from $OMARCHY_PATH, /usr/share/omarchy by default).
import { readFileSync, readdirSync, existsSync } from "node:fs"
import { createRequire } from "node:module"
import assert from "node:assert/strict"

const omarchy = process.env.OMARCHY_PATH || "/usr/share/omarchy"
const localesFile = omarchy + "/default/i18n/locales.json"
const pluralFile = omarchy + "/shell/Commons/Plural.js"
for (const f of [localesFile, pluralFile])
  if (!existsSync(f)) throw new Error(`${f} not found: set OMARCHY_PATH to an Omarchy checkout`)

const Plural = createRequire(import.meta.url)(pluralFile)
const languages = Object.keys(JSON.parse(readFileSync(localesFile, "utf8")))
const dir = new URL("../i18n/", import.meta.url)
const load = code => JSON.parse(readFileSync(new URL(code + ".json", dir), "utf8"))
const en = load("en")

// What the user types or opens stays as it is: commands such as "/login" or
// "/soloist update", the redirect URI and the dashboard address.
const literals = s => (s.match(/https?:\/\/\S+?(?=[,.]?(\s|$))|developer\.spotify\.com\S*?(?=[,.]?(\s|$))|\/[a-z]+( setup| update)?/g) || [])

const placeholders = s => (s.match(/%\d/g) || []).sort().join(",")
const forms = v => typeof v === "string" ? [v] : Object.values(v)

// Every test runs, so one missing catalog doesn't hide problems in the others.
let passed = 0, failed = 0
function test(name, fn) {
  try { fn(); passed++; console.log("ok", name) }
  catch (e) { failed++; console.log("FAIL", name + ":", e.message.split("\n")[0]) }
}

test("every Omarchy language has a catalog, and there are no others", () => {
  const files = readdirSync(dir).filter(f => f.endsWith(".json")).map(f => f.slice(0, -5)).sort()
  assert.deepEqual(files, [...languages].sort())
})

for (const code of languages.filter(c => c !== "en")) {
  test(`${code}: same keys, placeholders and plural forms as English`, () => {
    const t = load(code)
    assert.deepEqual(Object.keys(t).sort(), Object.keys(en).sort())
    for (const key of Object.keys(en)) {
      const want = en[key], got = t[key]
      if (typeof want === "string") {
        assert.equal(typeof got, "string", key)
        assert.equal(placeholders(got), placeholders(want), key)
      } else {
        assert.deepEqual(Object.keys(got).sort(), [...Plural.categories(code)].sort(), key)
        for (const form of Object.values(got)) assert.equal(placeholders(form), placeholders(want.other), key)
      }
      for (const s of forms(got)) {
        assert.ok(s.trim().length > 0, `${key} is empty`)
        assert.ok(!/[<>]/.test(s), `${key} has markup`)
      }
    }
    for (const key of Object.keys(en))
      for (const form of forms(t[key]))
        for (const literal of literals(forms(en[key])[0])) assert.ok(form.includes(literal), `${key} lost ${literal}`)
  })
}

console.log(`${passed} passed, ${failed} failed`)
if (failed) process.exit(1)
