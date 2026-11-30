import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

// On Windows, Pyodide reports POSIX-style interpreter paths. If the managed
// Python install lives on another drive, uv rewrites that to the project
// drive and the venv trampoline breaks. Keep installs on the project drive.
process.env.UV_PYTHON_INSTALL_DIR ||= path.join(root, ".uv-python");

function resolveUv() {
  const home = os.homedir();
  const candidates = [
    process.env.UV_BIN,
    path.join(home, ".local", "bin", process.platform === "win32" ? "uv.exe" : "uv"),
    path.join(home, ".cargo", "bin", process.platform === "win32" ? "uv.exe" : "uv"),
    path.join(home, "AppData", "Local", "Programs", "uv", "uv.exe"),
  ].filter(Boolean);

  for (const candidate of candidates) {
    try {
      if (fs.existsSync(candidate)) {
        return candidate;
      }
    } catch {
      // ignore
    }
  }

  const lookup = process.platform === "win32"
    ? spawnSync("where.exe", ["uv"], { encoding: "utf8", windowsHide: true })
    : spawnSync("which", ["uv"], { encoding: "utf8" });

  if (lookup.status === 0) {
    const found = lookup.stdout
      .split(/\r?\n/)
      .map((line) => line.trim())
      .find(Boolean);
    if (found) {
      return found;
    }
  }

  return null;
}

const uvBin = resolveUv();
if (!uvBin) {
  console.error(
    "Could not find `uv`.\n" +
      "Install it from https://docs.astral.sh/uv/getting-started/installation/\n" +
      "Typical Windows location: %USERPROFILE%\\.local\\bin\\uv.exe",
  );
  process.exit(1);
}

// pywrangler itself shells out to `uv` by bare name. Ensure that directory is
// on PATH for this process tree (Cursor/npm shells often omit ~/.local/bin).
const uvDir = path.dirname(uvBin);
const pathKey = process.platform === "win32" ? "Path" : "PATH";
const currentPath = process.env[pathKey] || process.env.PATH || "";
const pathParts = currentPath.split(path.delimiter).filter(Boolean);
if (!pathParts.some((p) => path.resolve(p) === path.resolve(uvDir))) {
  process.env[pathKey] = `${uvDir}${path.delimiter}${currentPath}`;
  process.env.PATH = process.env[pathKey];
}
process.env.UV_BIN = uvBin;

const args = ["run", "pywrangler", ...process.argv.slice(2)];
const child = spawn(uvBin, args, {
  stdio: "inherit",
  cwd: root,
  env: process.env,
  windowsHide: true,
  shell: false,
});

child.on("error", (err) => {
  console.error(`Failed to start uv (${uvBin}): ${err.message}`);
  process.exit(1);
});

child.on("exit", (code, signal) => {
  if (signal) {
    process.exit(1);
  }
  process.exit(code ?? 1);
});
