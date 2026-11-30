# Single entry point for this repository.
#
# Every target runs on the host so the inner loop stays fast.

SHELL := /bin/bash
# A failing stage of a recipe pipeline must fail the recipe.
.SHELLFLAGS := -o pipefail -c
UV := uv
UI_PORT ?= 8765
PYTEST_ARGS ?=
FRESH ?=
MAX_FILE_LINES := 250
MAX_FUNCTION_LINES := 100
SECCOMP_PROFILE ?= seccomp/vsock.json
BRIDGE_DIR ?= /mnt/c/Users/example/AppData/Local/email_sorter
CONFIG_DIR ?= $(HOME)/.config/email_sorter
STATE_DIR ?= $(HOME)/.local/state/email_sorter
CMD ?= run --config /config/config.yaml

.DEFAULT_GOAL := help
.PHONY: help sync lock-check test mutation mutation-gate lint fmt check file-length function-length no-monkeypatch no-os-environ ruff typecheck complexity coverage seccomp-check bridge-venv image run ui-sync ui-build ui-typecheck ui-lint ui-audit ui-coverage ui-mutation ui-package ui-check ui-image ui

help: ## Show this help
	@echo "usage: make <target>"
	@echo ""
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

sync: ## Install the project into .venv (CI is set: --frozen, no silent re-resolve)
	$(UV) sync $(if $(CI),--frozen,)
	@# CI jobs that need the Node toolchain call ui-sync themselves.
	$(if $(CI),,$(MAKE) ui-sync)

# frontend/ is host-only Node. `npx` resolves bins from the current directory's
# node_modules, so every recipe runs from it; `--no` makes a missing tool fail
# instead of being downloaded.

ui-sync: ## Install frontend/'s Node toolchain from the lock file
	npm ci --prefix frontend

ui-build: ## Build frontend/dist
	cd frontend && npm run build

ui-typecheck: ## Fail on any tsc error in frontend/
	cd frontend && npx --no -- tsc --noEmit

ui-lint: ## ESLint (no warnings allowed) and prettier --check over frontend/
	cd frontend && npx --no -- eslint . --max-warnings 0 && npx --no -- prettier --check .

ui-audit: ## knip: unused files, exports and dependencies in frontend/
	cd frontend && npx --no -- knip

ui-coverage: ## Run frontend/'s tests and fail under 100% coverage
	cd frontend && npx --no vitest run --coverage

ui-mutation: ## Run Stryker over frontend/src/core and fail under 100% (not part of check); UI_MUTATE=glob scopes it
	cd frontend && npx --no stryker run $(if $(UI_MUTATE),--mutate '$(UI_MUTATE)',)

# First measured size-limit total (JS + CSS, gzip level 9): about 71 KiB; the limit is 90 KiB.
ui-package: ## dist/ holds exactly index.html and one hashed JS and CSS file, the JS under its size-limit; needs `ui-build`
	@cd frontend && files=$$(find dist -type f | sort); status=0; \
	for pattern in dist/index.html 'dist/assets/index-*.js' 'dist/assets/index-*.css'; do \
		found=0; for f in $$files; do [[ $$f == $$pattern ]] && found=1; done; \
		[ $$found = 1 ] || { echo "- $$pattern"; status=1; }; \
	done; \
	for f in $$files; do \
		known=0; for pattern in dist/index.html 'dist/assets/index-*.js' 'dist/assets/index-*.css'; do [[ $$f == $$pattern ]] && known=1; done; \
		[ $$known = 1 ] || { echo "+ $$f"; status=1; }; \
	done; \
	[ $$status = 0 ] || { echo 'dist/ differs from the expected file list ("-" missing, "+" unexpected).'; exit 1; }
	cd frontend && npx --no size-limit

ui-check: ## Build, then every frontend gate in parallel
	@$(MAKE) ui-build
	@$(MAKE) $(PARALLEL) ui-typecheck ui-lint ui-audit ui-coverage ui-package

lock-check: ## Fail if uv.lock is out of sync with pyproject.toml
	$(UV) lock --check

test: ## Run the test suite
	$(UV) run pytest $(PYTEST_ARGS)

mutation: ## mutmut over src; fails below 100%. FRESH=1 starts over
	@# mutmut reuses mutants/ and misses .py changes: score with FRESH=1.
	@# The score line is floored to a tenth, so 99.95% never prints as "100%".
	@# The stats are removed first, as export-cicd-stats exits 0 without writing.
	@set -uo pipefail; \
	$(if $(filter 1,$(FRESH)),rm -rf mutants;) \
	rm -f mutants/mutmut-cicd-stats.json; \
	$(UV) run mutmut run && $(UV) run mutmut export-cicd-stats \
		|| { echo "mutmut failed"; exit 1; }; \
	stats=mutants/mutmut-cicd-stats.json; \
	jq -r '(.total - .skipped) as $$t | "killed \(.killed) survived \(.survived) timeout \(.timeout) no_tests \(.no_tests) score \(if $$t > 0 then ((.killed + .timeout) * 1000 / $$t | floor) / 10 else 0 end)%"' \
		"$$stats" || exit 1; \
	jq -e '.total - .skipped > 0 and .killed + .timeout == .total - .skipped' "$$stats" >/dev/null \
		|| { echo "below 100%"; exit 1; }

lint: file-length function-length no-monkeypatch no-os-environ ## Ruff + the file-length, function-length, no-monkeypatch and no-os-environ rules
	$(UV) run ruff check .
	$(UV) run ruff format --check .

fmt: ## Format and apply safe fixes
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

PARALLEL := -j $(if $(filter output-sync,$(.FEATURES)),--output-sync=target)

check: ## Every per-change gate, in parallel; before merge, mutation-gate too
	@# `coverage` runs the whole suite, so `test` would only run it twice.
	@$(MAKE) $(PARALLEL) lock-check lint typecheck coverage seccomp-check
	@# After the Python group, not inside it: pytest's workers and the Node gates
	@# must not run at the same time on a low-RAM host.
	@$(MAKE) ui-check

seccomp-check: ## Fail unless the seccomp profile allows socket() for AF_VSOCK (40)
	@# The stock file has 30 other socket entries, so match the whole entry.
	jq -e 'any(.syscalls[]; .names == ["socket"] and .action == "SCMP_ACT_ALLOW" and .args == [{"index":0,"value":40,"op":"SCMP_CMP_EQ"}])' $(SECCOMP_PROFILE) >/dev/null

bridge-venv: ## Install this package and pywin32 into the Windows bridge venv
	@# The wheel is built into a staging dir, so a failed build keeps the old wheels.
	@set -euo pipefail; \
	venv=$(BRIDGE_DIR)/bridge-venv; py=$$venv/Scripts/python.exe; stage=$(BRIDGE_DIR)/wheels.new; \
	if [ ! -f "$$py" ]; then win=$$(wslpath -w "$$venv"); py.exe -3.14 -m venv "$$win"; fi; \
	rm -rf "$$stage"; $(UV) build --wheel -o "$$stage"; \
	wheels=("$$stage"/email_sorter-*.whl); \
	if [ $${#wheels[@]} -ne 1 ] || [ ! -f "$${wheels[0]}" ]; then \
		echo "expected exactly one wheel in $$stage, found: $${wheels[*]}"; exit 1; \
	fi; \
	winwheel=$$(wslpath -w "$${wheels[0]}"); \
	"$$py" -m pip --disable-pip-version-check install pywin32==312; \
	"$$py" -m pip --disable-pip-version-check install --no-deps --force-reinstall "$$winwheel"; \
	rm -rf $(BRIDGE_DIR)/wheels; mv "$$stage" $(BRIDGE_DIR)/wheels

image: ## Build the container image (the Python app, without the UI)
	docker build --target app -t email-sorter .

ui-image: ## Build the container image that also serves the built UI from /app/static
	docker build --target ui -t email-sorter-ui .

ui: ## Serve the rules editor at 127.0.0.1:UI_PORT from the UI image (build it with ui-image)
	@test -d $(CONFIG_DIR) || { echo "missing $(CONFIG_DIR)"; exit 1; }
	docker run --rm --init --user 1000:1000 --cap-drop ALL --security-opt no-new-privileges \
		--memory 64m -p 127.0.0.1:$(UI_PORT):8765 -v $(CONFIG_DIR):/config \
		email-sorter-ui email-sorter ui --config /config/config.yaml --host 0.0.0.0 --port 8765 --static-dir /app/static

run: ## Run the hardened container; CMD=... overrides the email-sorter command
	@# -w: Windows interop fails with "Invalid argument" when the cwd is not a mounted Windows path.
	@# A missing mount source would be created as a root-owned dir; an unset WSL_INTEROP would pass empty.
	@for d in $(BRIDGE_DIR) /init /run/WSL; do test -e "$$d" || { echo "missing $$d: not WSL2, or the bridge dir is absent"; exit 1; }; done
	@test -n "$$WSL_INTEROP" || { echo "WSL_INTEROP is unset"; exit 1; }
	mkdir -p $(CONFIG_DIR) $(STATE_DIR)
	docker run --rm --init --user 1000:1000 --cap-drop ALL --security-opt no-new-privileges \
		--security-opt seccomp=$(SECCOMP_PROFILE) -w $(BRIDGE_DIR) \
		-v $(BRIDGE_DIR):$(BRIDGE_DIR):ro \
		-v /init:/init:ro -v /run/WSL:/run/WSL -e WSL_INTEROP="$$WSL_INTEROP" \
		-v $(CONFIG_DIR):/config -v $(STATE_DIR):/data \
		email-sorter email-sorter $(CMD)

mutation-gate: ## The 100% mutmut gate, FRESH; green before merge, run once per change
	@$(MAKE) mutation FRESH=1

coverage: ## Run the suite and fail if src coverage is under pyproject's fail_under
	@# skip-covered so a failure names the files with gaps instead of burying them.
	$(UV) run pytest --cov --cov-report=term-missing:skip-covered $(PYTEST_ARGS)

file-length: ## Fail on any source file over $(MAX_FILE_LINES) lines
	@bad=$$(find src tests -name '*.py' -not -path '*/.venv/*' -not -path '*/node_modules/*' -not -path '*/mutants/*' -print0 \
		| xargs -0 -r -n1 awk 'END { if (FNR > $(MAX_FILE_LINES)) print FILENAME " (" FNR " lines)" }') \
		|| { echo "file-length scan failed"; exit 1; }; \
	if [ -n "$$bad" ]; then \
		echo "files over $(MAX_FILE_LINES) lines:"; echo "$$bad"; exit 1; \
	fi

function-length: ## Fail on any function over $(MAX_FUNCTION_LINES) lines
	@# PLR0915 (in `ruff`, below) proxies this via statement count, not a line
	@# count; this is the literal check CLAUDE.md's rule names. AST-based: a
	@# function's own span excludes any function/class nested directly inside it.
	$(UV) run python scripts/function_length.py --max-lines $(MAX_FUNCTION_LINES)

ruff: ## Fail on any ruff lint violation (the full select list in pyproject.toml)
	$(UV) run ruff check .

typecheck: ## Fail on any basedpyright error (typeCheckingMode = "all" in pyproject.toml)
	$(UV) run basedpyright

complexity: ## Fail on any function over the mccabe limit in pyproject.toml
	$(UV) run ruff check --select C901 .

no-monkeypatch: ## Fail on any monkeypatch fixture use or mock-library patches
	@bad=$$(grep -rnE \
		'\bmonkeypatch\b|unittest\.mock|\bMock\(|\bMagicMock\(|@patch\(|mock\.patch\(' \
		--include='*.py' src tests); rc=$$?; \
	if [ $$rc -gt 1 ]; then echo "grep failed (exit $$rc)"; exit 1; fi; \
	if [ -n "$$bad" ]; then \
		echo "monkeypatch/mock patches found — inject a fake through a real"; \
		echo "parameter instead (see CLAUDE.md's hard rules):"; \
		echo "$$bad"; exit 1; \
	fi

no-os-environ: ## Fail on any os.environ/getenv use
	@bad=$$(grep -rnE \
		'os\.environ|getenv' \
		--include='*.py' src tests); rc=$$?; \
	if [ $$rc -gt 1 ]; then echo "grep failed (exit $$rc)"; exit 1; fi; \
	if [ -n "$$bad" ]; then \
		echo "os.environ/getenv found — read it off the config file instead"; \
		echo "(see CLAUDE.md's hard rules):"; \
		echo "$$bad"; exit 1; \
	fi
