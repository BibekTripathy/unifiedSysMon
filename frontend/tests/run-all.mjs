// Runs every tests/*.test.mjs in its own node process, from the frontend folder.
import { spawnSync } from 'node:child_process'
import { readdirSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const testsDir = path.dirname(fileURLToPath(import.meta.url))
const frontendDir = path.dirname(testsDir)

const files = readdirSync(testsDir)
  .filter((f) => f.endsWith('.test.mjs'))
  .sort()

if (files.length === 0) {
  console.error('No *.test.mjs files found in tests/')
  process.exit(1)
}

let failed = 0
for (const file of files) {
  const rel = `tests/${file}`
  const result = spawnSync(
    process.execPath,
    ['--import', './tests/register-loader.mjs', rel],
    { cwd: frontendDir, stdio: 'inherit' },
  )
  const ok = result.status === 0
  if (!ok) failed += 1
  console.log(`${ok ? 'PASS' : 'FAIL'} ${rel}`)
}

console.log(`${files.length - failed}/${files.length} test files passed`)
process.exit(failed ? 1 : 0)
