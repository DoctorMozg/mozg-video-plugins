.PHONY: help fmt lint types test js sync contracts validate hooks static check gate eval

SUITES := tests $(patsubst %/,%,$(wildcard plugins/*/tests/))
PLUGINS := $(patsubst %/,%,$(wildcard plugins/*/))
SEEDS ?= 0 1 12345
MYPY ?= mypy
EVAL_PLUGINS := $(patsubst plugins/%/evals/,%,$(wildcard plugins/*/evals/))

# Pinned, so a run is reproducible; bump the sha to take a newer mzeval.
MZEVAL ?= uvx --from git+https://github.com/DoctorMozg/mozg-eval-pipelines@2ff64ed mzeval
EVAL_DRIVER ?= claude
EVAL_MODEL ?= $(if $(filter codex,$(EVAL_DRIVER)),gpt-6.1-sol,sonnet)
# Pinned, so judge-scored results stay comparable across runs. Needs ANTHROPIC_API_KEY.
EVAL_JUDGE ?= anthropic:claude-haiku-5-5
EVAL_MAX_USD ?= 5
EVAL_RUNS ?=
# Each job is a model session on your credential, so jobs share one rate limit.
EVAL_JOBS ?= 4
# Extra `mzeval run` flags for one run, such as `--case 'plan-*'` or `--ablation`.
EVAL_ARGS ?=

# xdist workers per suite. The suites run side by side on 16 threads, so each gets a share sized to
# its work; `make test TEST_WORKERS=0` runs every suite in one process, for readable failures.
TEST_WORKERS ?= 4
test/tests: TEST_WORKERS = 2
test/plugins/davinci-resolve/tests: TEST_WORKERS = 6
test/plugins/fal-media/tests: TEST_WORKERS = 5
test/plugins/dramaturgy/tests: TEST_WORKERS = 3
test/plugins/ffmpeg-render/tests: TEST_WORKERS = 3
test/plugins/animation/tests: TEST_WORKERS = 1

help:
	@echo "Targets:"
	@echo "  fmt     Format and auto-fix Python"
	@echo "  lint    ruff check, ruff format --check, the skill lint and mzeval's check of every eval case"
	@echo "  types   mypy --strict on tools, tests and plugin sources"
	@echo "  test    pytest on the repo tests and each plugin, side by side, each in its own process (live_claude, live_ml and live_render excluded)"
	@echo "  js      node --test on the review page's script, the ffkit motion curves and the animkit stage"
	@echo "  sync    copy contract schemas into the plugins that consume them"
	@echo "  contracts  fail when a plugin's contract copy differs from its source"
	@echo "  validate   claude plugin validate --strict everywhere, bin/ warning accepted"
	@echo "  hooks   pre-commit on all tracked files"
	@echo "  static  lint + types + js + contracts + validate + hooks, in parallel"
	@echo "  check   static, then test"
	@echo "  gate    static once, then test under each of SEEDS ($(SEEDS))"
	@echo "  eval PLUGIN=<n>  run a plugin's eval cases with mzeval (EVAL_DRIVER, EVAL_MODEL, EVAL_RUNS,"
	@echo "          EVAL_JOBS, EVAL_MAX_USD, EVAL_JUDGE, EVAL_ARGS; spends tokens)"

fmt:
	ruff format .
	ruff check --fix .

# The 1.1 case.yaml files stay the source. mzeval's import rejects unknown keys and grader
# options, which claude plugin eval ignores without a word, and its lint checks the result.
lint:
	ruff check .
	ruff format --check .
	python3 tools/lint_skills.py
	@for plugin in $(EVAL_PLUGINS); do \
	  rm -rf ".mz/mzeval-cases/$$plugin"; \
	  $(MZEVAL) import claude-plugin-eval "plugins/$$plugin/evals" --out ".mz/mzeval-cases/$$plugin" || exit 1; \
	  $(MZEVAL) lint ".mz/mzeval-cases/$$plugin" || exit 1; \
	done

# Each plugin is checked on its own: test and script module names repeat across plugins.
# Separate caches let the runs go side by side; mypy refuses a folder without Python files.
types: types/tools $(PLUGINS:%=types/%)

types/tools:
	$(MYPY) --cache-dir .mypy_cache/tools tools tests

types/plugins/%:
	@plugin=plugins/$*; [ -d "$$plugin/src" ] || exit 0; extra=; \
	for dir in scripts hooks bin; do \
	  find "$$plugin/$$dir" -maxdepth 1 -name '*.py' 2>/dev/null | grep -q . && extra="$$extra $$plugin/$$dir"; \
	done; \
	MYPYPATH="$$plugin/tests:$$plugin/scripts" $(MYPY) --cache-dir .mypy_cache/$* "$$plugin/src" "$$plugin/tests" $$extra

# One process per suite: each has its own conftest, and `from conftest import` takes the first one loaded.
# Each suite keeps its own cache, so suites running side by side never overwrite each other's lastfailed.
test:
	$(MAKE) -j -O $(SUITES:%=test/%)

test/%:
	pytest -q -n $(TEST_WORKERS) -o cache_dir=.pytest_cache/$(subst /,_,$*) $*

js:
	node --test contracts/review-page/tests/*.test.js plugins/ffmpeg-render/tests/js/*.test.js plugins/animation/tests/js/*.test.js

sync:
	python3 tools/sync_contracts.py

contracts:
	python3 tools/sync_contracts.py --check

validate: validate/. $(PLUGINS:%=validate/%)

validate/%:
	python3 tools/validate_plugin.py $*

hooks:
	pre-commit run --all-files

static:
	$(MAKE) -j -O lint types js contracts validate hooks

check: static test
	@echo ""
	@echo "All checks passed."

eval:
	@test -n "$(PLUGIN)" || { echo "usage: make eval PLUGIN=<name> [EVAL_DRIVER=codex] [EVAL_RUNS=1] [EVAL_ARGS=...]"; exit 2; }
	@test -d "plugins/$(PLUGIN)/evals" || { echo "plugins/$(PLUGIN)/evals does not exist"; exit 2; }
	@rm -rf ".mz/mzeval-cases/$(PLUGIN)"
	$(MZEVAL) import claude-plugin-eval "plugins/$(PLUGIN)/evals" --out ".mz/mzeval-cases/$(PLUGIN)"
	$(MZEVAL) run ".mz/mzeval-cases/$(PLUGIN)" --driver "$(EVAL_DRIVER)" --model "$(EVAL_MODEL)" \
		--judge "$(EVAL_JUDGE)" --max-cost-usd "$(EVAL_MAX_USD)" --jobs "$(EVAL_JOBS)" \
		$(if $(EVAL_RUNS),--runs "$(EVAL_RUNS)") $(EVAL_ARGS)

# Only pytest depends on the hash seed, so the static checks run once.
gate: static
	@for seed in $(SEEDS); do PYTHONHASHSEED=$$seed $(MAKE) test || exit 1; done
	@echo ""
	@echo "Gate passed under seeds $(SEEDS)."
