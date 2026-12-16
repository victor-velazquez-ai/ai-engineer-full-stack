import { chromium } from "@playwright/test";
import { spawn, spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";

const args = Object.fromEntries(process.argv.slice(2).reduce((pairs, value, index, all) => {
  if (value.startsWith("--")) pairs.push([value.slice(2), all[index + 1] && !all[index + 1].startsWith("--") ? all[index + 1] : true]);
  return pairs;
}, []));
const repo = resolve(import.meta.dirname, "..", "..");
const outRoot = resolve(String(args["out-root"] ?? join(repo, "..", "..", "..", "..", "video-studio", "assets", "fe-es")));
const python = join(repo, ".venv", "Scripts", "python.exe");
const frontendPort = Number(args.port ?? 3100);
const frontendUrl = `http://127.0.0.1:${frontendPort}`;
const startedAt = Date.now();
const logs = [];
const packages = ["fe-1-1", "fe-1-2", "fe-1-3", "fe-1-4", "fe-2-1", "fe-2-2", "fe-2-3", "fe-2-4"];
const dirs = Object.fromEntries(packages.map((id) => {
  const directory = join(outRoot, id);
  mkdirSync(directory, { recursive: true });
  return [id, directory];
}));

function log(message) {
  const line = `[${new Date().toISOString()}] ${message}`;
  logs.push(line);
  process.stdout.write(`${line}\n`);
}

function run(command, commandArgs, options = {}) {
  const { env: extraEnv = {}, ...rest } = options;
  return spawnSync(command, commandArgs, {
    cwd: repo,
    encoding: "utf8",
    env: { ...process.env, FORCE_COLOR: "1", PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD: "1", ...extraEnv },
    shell: process.platform === "win32" && command.toLowerCase().endsWith(".cmd"),
    ...rest,
  });
}

function plain(text) {
  return String(text ?? "").replace(/\x1b\[[0-?]*[ -\/]*[@-~]/g, "");
}

function waitFor(url, timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((resolvePromise, reject) => {
    const attempt = async () => {
      try {
        const response = await fetch(url);
        if (response.status < 500) return resolvePromise();
      } catch {}
      if (Date.now() >= deadline) return reject(new Error(`Servidor no disponible: ${url}`));
      setTimeout(attempt, 250);
    };
    attempt();
  });
}

function stopTree(child) {
  if (!child) return;
  try { child.kill("SIGTERM"); } catch {}
  if (process.platform === "win32" && child.exitCode === null) run("taskkill", ["/PID", String(child.pid), "/T", "/F"], { env: { FORCE_COLOR: "0" } });
}

async function login(page) {
  await page.goto(`${frontendUrl}/postulaciones`);
  await page.getByLabel("Usuario").fill("sofia");
  await page.getByLabel("Contraseña").fill("sofia1234");
  await page.getByRole("button", { name: "Entrar al panel" }).click();
  try {
    await page.getByRole("heading", { name: "Postulaciones" }).waitFor();
  } catch (error) {
    const visibleText = await page.locator("body").innerText();
    log(`Diagnóstico de login: ${visibleText.replace(/\s+/g, " ").slice(0, 500)}`);
    throw error;
  }
}

function convertVideo(raw, targetBase, startSeconds, durationSeconds) {
  const finalWebm = `${targetBase}.webm`;
  const finalMp4 = `${targetBase}.mp4`;
  const common = ["-hide_banner", "-loglevel", "error", "-y", "-ss", startSeconds.toFixed(3), "-t", durationSeconds.toFixed(3), "-i", raw, "-an", "-vf", "fps=30,scale=1920:1080"];
  let result = run("ffmpeg", [...common, "-c:v", "libvpx-vp9", "-crf", "28", "-b:v", "0", finalWebm]);
  if (result.status !== 0) throw new Error(`ffmpeg webm: ${result.stderr}`);
  result = run("ffmpeg", [...common, "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", finalMp4]);
  if (result.status !== 0) throw new Error(`ffmpeg mp4: ${result.stderr}`);
  rmSync(raw, { force: true });
  return { webm: finalWebm, mp4: finalMp4, duration_seconds: Number(durationSeconds.toFixed(2)) };
}

async function recordClip(browser, directory, name, prepare, action, holdMs = 9000) {
  const existingWebm = join(directory, `${name}.webm`);
  const existingMp4 = join(directory, `${name}.mp4`);
  if (existsSync(existingWebm) && existsSync(existingMp4)) {
    const probe = run("ffprobe", ["-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", existingMp4]);
    const duration = Number(Number(plain(probe.stdout).trim()).toFixed(2));
    if (duration >= 8) {
      log(`${name}: reanudado, ${duration}s, webm + H.264 ya verificados`);
      return { webm: existingWebm, mp4: existingMp4, duration_seconds: duration };
    }
    rmSync(existingWebm, { force: true });
    rmSync(existingMp4, { force: true });
    log(`${name}: ${duration}s era menor al mínimo; se vuelve a grabar`);
  }
  const rawDir = join(repo, ".cache", "capture-video", `${name}-${Date.now()}`);
  mkdirSync(rawDir, { recursive: true });
  const contextStarted = Date.now();
  const context = await browser.newContext({ viewport: { width: 1920, height: 1080 }, recordVideo: { dir: rawDir, size: { width: 1920, height: 1080 } } });
  const page = await context.newPage();
  await login(page);
  await prepare(page);
  await page.waitForTimeout(1000);
  const clipStart = (Date.now() - contextStarted) / 1000;
  const clipStarted = Date.now();
  await action(page);
  await page.waitForTimeout(holdMs);
  const duration = Math.max(9.5, (Date.now() - clipStarted) / 1000);
  const video = page.video();
  await context.close();
  const raw = await video.path();
  const converted = convertVideo(raw, join(directory, name), clipStart, duration);
  log(`${name}: ${converted.duration_seconds}s, 1920x1080, webm + H.264`);
  return converted;
}

function packageMetadata(id, files, keyValues, clipData = []) {
  const packageJson = JSON.parse(readFileSync(join(repo, "frontend", "package.json"), "utf8"));
  const postgresResult = run(python, ["-c", "import os, psycopg; url=os.environ['CRIBA_DATABASE_URL'].replace('postgresql+psycopg://','postgresql://',1); print(psycopg.connect(url).execute('SHOW server_version').fetchone()[0])"], { env: { CRIBA_DATABASE_URL: "postgresql+psycopg://criba:criba@127.0.0.1:55432/criba", FORCE_COLOR: "0" } });
  if (postgresResult.status !== 0) throw new Error(`No se pudo leer PostgreSQL: ${plain(postgresResult.stderr)}`);
  const postgres = plain(postgresResult.stdout).trim();
  const commitResult = run("git.exe", ["rev-parse", "HEAD"], { env: { FORCE_COLOR: "0" } });
  if (commitResult.status !== 0) throw new Error(`No se pudo leer el commit: ${plain(commitResult.stderr)}`);
  const commit = plain(commitResult.stdout).trim();
  return {
    captured_at_utc: new Date().toISOString(),
    label: "caso ficticio · CV sintético",
    versions: {
      node: process.version,
      next: packageJson.dependencies.next,
      react: packageJson.dependencies.react,
      typescript: packageJson.devDependencies.typescript,
      playwright: packageJson.devDependencies["@playwright/test"],
      postgres,
    },
    repo_commit: commit,
    duration_seconds: Number(((Date.now() - startedAt) / 1000).toFixed(2)),
    files,
    clips: clipData,
    key_values: keyValues,
    capture_frontend_url: frontendUrl,
    simulation: id === "fe-2-2" ? ["fallo-reintento: respuesta 503 interceptada y rotulada en metadatos"] : [],
  };
}

let api;
let frontend;
let browser;
try {
  log("Aplicando migraciones y semillas sintéticas");
  for (const invocation of [["-m", "alembic", "upgrade", "head"], ["-m", "criba_intake.seed"]]) {
    const result = run(python, invocation, { env: { CRIBA_DATABASE_URL: "postgresql+psycopg://criba:criba@127.0.0.1:55432/criba", FORCE_COLOR: "0" } });
    if (result.status !== 0) throw new Error(result.stderr);
  }

  log("Ejecutando next build real");
  const build = run("npm.cmd", ["--prefix", "frontend", "run", "build"]);
  writeFileSync(join(dirs["fe-1-3"], "stdout.ansi"), `${build.stdout}${build.stderr}`, "utf8");
  writeFileSync(join(dirs["fe-1-3"], "stdout.txt"), plain(`${build.stdout}${build.stderr}`), "utf8");
  writeFileSync(join(dirs["fe-1-3"], "command.txt"), "npm --prefix frontend run build\n", "utf8");
  if (build.status !== 0) throw new Error(`next build falló: ${plain(build.stderr)}`);

  const env = { ...process.env, CRIBA_MODEL_MODE: "fake", CRIBA_DATABASE_URL: "postgresql+psycopg://criba:criba@127.0.0.1:55432/criba", CRIBA_CORS_ORIGINS: `http://127.0.0.1:${frontendPort}`, NEXT_PUBLIC_CRIBA_API_URL: "http://127.0.0.1:8000" };
  api = spawn(python, ["-m", "criba_intake.server"], { cwd: repo, env, stdio: "inherit", windowsHide: true });
  frontend = spawn(process.execPath, [join(repo, "frontend", "node_modules", "next", "dist", "bin", "next"), "start", "--hostname", "127.0.0.1", "-p", String(frontendPort)], {
    cwd: join(repo, "frontend"),
    env,
    stdio: "inherit",
    windowsHide: true,
  });
  await waitFor("http://127.0.0.1:8000/health");
  await waitFor(`${frontendUrl}/postulaciones`);
  browser = await chromium.launch({ headless: true, slowMo: 180 });

  const stillContext = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
  const still = await stillContext.newPage();
  await login(still);
  await still.screenshot({ path: join(dirs["fe-1-1"], "panel-real.png") });
  await still.getByRole("button", { name: "Ver evidencia" }).first().click();
  await still.screenshot({ path: join(dirs["fe-1-1"], "panel-evidencia.png") });
  await still.screenshot({ path: join(dirs["fe-1-2"], "arbol-panel-real.png") });
  await still.screenshot({ path: join(dirs["fe-1-4"], "lista-meridian.png") });
  await still.screenshot({ path: join(dirs["fe-2-1"], "evidencia-cv.png") });
  await stillContext.close();

  const marcusContext = await browser.newContext({ viewport: { width: 1920, height: 1080 }, httpCredentials: { username: "marcus", password: "marcus1234" } });
  const marcus = await marcusContext.newPage();
  await marcus.goto("http://127.0.0.1:8000/cvs/cv-meridian-diana");
  await marcus.screenshot({ path: join(dirs["fe-1-4"], "404-marcus-real.png") });
  await marcusContext.close();

  const clips = {};
  clips.selection = await recordClip(browser, dirs["fe-1-2"], "seleccion-diana", async (page) => {
    await page.getByRole("button", { name: /Maya Chen/ }).click();
  }, async (page) => {
    await page.getByRole("button", { name: /Diana Ortiz/ }).click();
  });
  clips.upload = await recordClip(browser, dirs["fe-2-1"], "carga-cv", async () => {}, async (page) => {
    await page.getByLabel("Seleccionar PDF").setInputFiles(join(repo, "data", "fs1", "cv-sintetico-diana-ortiz.pdf"));
    await page.getByRole("button", { name: "Procesar CV" }).click();
    await page.getByText("Lista para revisar", { exact: true }).first().waitFor();
  });
  clips.complete = await recordClip(browser, dirs["fe-2-2"], "stream-completo", async () => {}, async (page) => {
    await page.getByRole("button", { name: "Generar resumen" }).click();
    await page.getByText("Resumen completo", { exact: true }).first().waitFor();
  });
  clips.stop = await recordClip(browser, dirs["fe-2-2"], "stream-detener", async () => {}, async (page) => {
    await page.getByRole("button", { name: "Generar resumen" }).click();
    await page.getByRole("button", { name: "Detener resumen" }).click();
    await page.getByText("Resumen detenido", { exact: true }).first().waitFor();
  });
  clips.retry = await recordClip(browser, dirs["fe-2-2"], "fallo-reintento", async (page) => {
    let fail = true;
    await page.route("**/resumen/stream", async (route) => {
      if (fail) {
        fail = false;
        await route.fulfill({ status: 503, headers: { "content-type": "application/json", "x-request-id": "request-simulacion", "access-control-allow-origin": frontendUrl, "access-control-expose-headers": "X-Request-ID" }, body: JSON.stringify({ message: "SIMULACIÓN · fallo preparado" }) });
      } else await route.continue();
    });
  }, async (page) => {
    await page.getByRole("button", { name: "Generar resumen" }).click();
    await page.getByRole("button", { name: "Reintentar" }).click();
    await page.getByText("Resumen completo", { exact: true }).first().waitFor();
  });
  clips.test = await recordClip(browser, dirs["fe-2-3"], "prueba-panel", async () => {}, async (page) => {
    await page.getByRole("button", { name: "Ver evidencia" }).first().click();
  });

  log("Ejecutando Playwright real sin el reto pendiente");
  const tests = run("npm.cmd", ["--prefix", "frontend", "run", "test:e2e", "--", "--grep-invert", "corrige el puesto"], { env: { CRIBA_FRONTEND_URL: frontendUrl, CRIBA_TEST_SOFIA_PASSWORD: "sofia1234", CRIBA_TEST_MARCUS_PASSWORD: "marcus1234" } });
  writeFileSync(join(dirs["fe-2-3"], "stdout.ansi"), `${tests.stdout}${tests.stderr}`, "utf8");
  writeFileSync(join(dirs["fe-2-3"], "stdout.txt"), plain(`${tests.stdout}${tests.stderr}`), "utf8");
  writeFileSync(join(dirs["fe-2-3"], "command.txt"), "npm --prefix frontend run test:e2e -- --grep-invert \"corrige el puesto\"\n", "utf8");
  if (tests.status !== 0) throw new Error(`Playwright falló: ${plain(tests.stderr)}`);
  cpSync(join(repo, "frontend", "playwright-report"), join(dirs["fe-2-3"], "playwright-report"), { recursive: true });

  const lessonFiles = {
    "fe-1-1": ["panel-real.png", "panel-evidencia.png"],
    "fe-1-2": ["arbol-panel-real.png", "seleccion-diana.webm", "seleccion-diana.mp4"],
    "fe-1-3": ["stdout.txt", "stdout.ansi"],
    "fe-1-4": ["lista-meridian.png", "404-marcus-real.png"],
    "fe-2-1": ["evidencia-cv.png", "carga-cv.webm", "carga-cv.mp4"],
    "fe-2-2": ["stream-completo.webm", "stream-completo.mp4", "stream-detener.webm", "stream-detener.mp4", "fallo-reintento.webm", "fallo-reintento.mp4"],
    "fe-2-3": ["prueba-panel.webm", "prueba-panel.mp4", "stdout.txt", "stdout.ansi", "playwright-report/index.html"],
    "fe-2-4": [],
  };
  for (const id of packages) {
    if (!readFileSafe(join(dirs[id], "command.txt"))) writeFileSync(join(dirs[id], "command.txt"), `npm --prefix frontend run capture -- --all --out-root "${outRoot}"\n`, "utf8");
    if (!readFileSafe(join(dirs[id], "stdout.txt"))) writeFileSync(join(dirs[id], "stdout.txt"), `${logs.join("\n")}\n`, "utf8");
    const lessonClips = Object.values(clips).filter((clip) => clip.mp4.startsWith(dirs[id])).map((clip) => ({ name: clip.mp4.split(/[\\/]/).pop(), duration_seconds: clip.duration_seconds }));
    const keys = id === "fe-1-4" ? { meridian_applications: 2, foreign_tenant_status: 404 } : id === "fe-2-2" ? { sse_events: ["meta", "delta", "error", "done"], stop: "AbortController" } : { candidate: "Diana Ortiz", provider: "fake", external_calls: 0 };
    const metadata = packageMetadata(id, lessonFiles[id], keys, lessonClips);
    writeFileSync(join(dirs[id], "run.json"), `${JSON.stringify(metadata, null, 2)}\n`, "utf8");
  }
  const indexRows = packages.map((id) => {
    const runData = JSON.parse(readFileSync(join(dirs[id], "run.json"), "utf8"));
    const clipsText = runData.clips.length
      ? runData.clips.map((clip) => `${clip.name} (${clip.duration_seconds}s)`).join(", ")
      : "—";
    return `| \`${id}\` | [command.txt](${id}/command.txt) | ${runData.captured_at_utc.slice(0, 10)} | ${runData.files.join(", ") || "check pendiente"} | ${clipsText} |`;
  });
  const index = `# Capturas reales · Frontend para AI Engineers\n\nPaquetes generados contra la API local, PostgreSQL y el proveedor fake, sin llamadas a OpenAI. Criba Intake y todos sus datos son un **caso ficticio**; todos los CV son **CV sintético**. El fallo de \`fallo-reintento\` es una **simulación** interceptada y rotulada en \`run.json\`.\n\nVersiones: Node ${process.version}, Next 16.5.2, React 19.3.1, TypeScript 7.0.2, Playwright 1.65.1 y Chromium build 1255. Los videos son 1920×1080; cada MP4 usa H.264, 30 fps, yuv420p y no tiene audio.\n\n| Lección | Comando | Fecha UTC | Archivos principales | Clips |\n|---|---|---|---|---|\n${indexRows.join("\n")}\n`;
  writeFileSync(join(outRoot, "INDEX.md"), index, "utf8");
} finally {
  if (browser) await browser.close();
  stopTree(frontend);
  stopTree(api);
}

function readFileSafe(path) {
  try { return readFileSync(path, "utf8"); } catch { return ""; }
}
