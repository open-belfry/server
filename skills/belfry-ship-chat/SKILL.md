---
name: belfry-ship-chat
description: Ship a new build of the Belfry chat (github.com/open-belfry/chat) into the server repository, so every belfry gets it on its next update. Use when asked to "ship chat", "ship chat <commit>", update the chat on the belfries, or make a "Ships chat …" commit like a2b6da5.
---

# Shipping the chat

Every belfry serves its chat at `chat.<domain>` from a prebuilt copy in this repository,
`infra/shipped-apps/chat/`. The chat's source is another repository, `open-belfry/chat`. To
"ship chat" is to build one chat commit, copy the build here, and commit it as **one "Ships chat"
commit**. `belfry update` then installs it on each belfry: `belfry apply` → `shipped_apps` in
`infra/scripts/belfry`.

Example: [a2b6da5](https://github.com/open-belfry/server/commit/a2b6da5314084214c65a4638b4aa906c083a79e7)
"Ships chat 0ed06a6: the belfry's names on the signed-out start screen too (belfry.json read at
start)". It changes `.build` and `index.html` and adds four new files in `assets/`.

## 1. Build the chat

In a checkout of `open-belfry/chat` (next to this repo: `../chat`):

```bash
git fetch origin && git switch --detach origin/main        # or the commit you were asked to ship
git status --porcelain                                     # must be empty: the build is that commit
npm ci
npm run typecheck
VITE_THEME=belfry npm run build                            # → dist/
SHA=$(git rev-parse --short HEAD)                          # e.g. 0ed06a6
```

- Ship only a commit that is **pushed** to `open-belfry/chat` (usually `main`). Its short hash
  goes into `.build`, the commit message and the chat's own "About Belfry" version, so it must
  exist upstream.
- **`VITE_THEME=belfry` is required.** It builds with base `/`, the title "Chat", the Belfry
  icons and a `manifest.webmanifest`. Without it you get the relative-path Open Source Village
  build, which breaks at `chat.<domain>/login/<username>`.
- Check `dist/index.html`: `<title>Chat</title>`, and `src="/assets/…"` (absolute, never `./`).

## 2. Copy it into this repository

From the server repository's root, on your working branch (not `infra/apps/chat`: that is
another image's source, SRV-15):

```bash
cp -R ../chat/dist/. infra/shipped-apps/chat/              # add and overwrite; never delete
echo "$SHA" > infra/shipped-apps/chat/.build
```

- **Never delete old files in `assets/`** (no `rsync --delete`, no `rm -rf` first). Phones that
  still run the previous version (a cached `index.html`, the service worker) load their own hashed
  files. Unused old assets are harmless, and the folder keeps every one.
- **`.build` must change.** `belfry apply` reinstalls the chat on a belfry only when
  `infra/shipped-apps/chat/.build` differs from the installed one. A build whose files changed
  but whose `.build` didn't never reaches anyone.
- Don't edit the built files by hand. The community's name and stylesheet are put in at install
  time (`app_brand`), not here.

## 3. Check the diff

```bash
git status --short infra/shipped-apps/chat
git diff infra/shipped-apps/chat/.build infra/shipped-apps/chat/index.html
grep -o '/assets/index-[^"]*\.js' infra/shipped-apps/chat/index.html | sed 's|^/|infra/shipped-apps/chat/|' | xargs ls
```

Expect `M .build` (old → new hash), `M index.html` (a new `index-<hash>.js`), new files `A
assets/…`, and sometimes `M sw.js`, `boot.js` or `manifest.webmanifest`. Nothing outside
`infra/shipped-apps/chat/`, and no `D` lines. If `index.html` is unchanged, the build produced
the same bundle: is it really a new commit?

Optional: serve it and open it once with `python3 -m http.server 4391 -d infra/shipped-apps/chat`.
It is the real build, so it talks to a belfry only from `chat.<domain>`.

## 4. Commit: one commit, only the chat

```bash
git add infra/shipped-apps/chat
git commit -F - <<EOF
Ships chat $SHA: <what changed for people, in one line>

<trailers your session requires (Co-Authored-By, Claude-Session)>
EOF
```

- Subject: `Ships chat <short hash>: <summary>`. The summary says what people will notice, from
  the chat commits since the previous `.build`
  (`git -C ../chat log --oneline <old .build>..<new>`). It's one line in the repo's plain style,
  without the chat's internal test names. Several chat commits make one summary
  ("ticks part 2, group receipts: …").
- Nothing else goes in this commit: server changes the chat needs get their own commit before it.
  A chat that needs a new server endpoint ships after that endpoint is on `main`.

## 5. Get it to the belfries

- Push to `main` the way this repository is normally pushed (ask if you aren't sure you may).
  Each belfry gets it with `belfry update` (as root on the box), which runs `belfry apply`:
  "Updating the shipped app chat".
- **Leave alone:** a belfry where an admin removed the chat (`infra/data/apps/_removed/chat`) or
  installed their own build (no `.build` in `infra/data/apps/chat/`). That is on purpose.
- **Check on a belfry:**
  - `curl -s https://chat.<domain>/ | grep -o '/assets/index-[^"]*\.js'` shows the new bundle.
  - The chat's About Belfry shows `<hash> · <date>`.
- After a deploy, say what went out and what no real person has tried yet (SRV-18).
