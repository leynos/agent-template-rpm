.PHONY: help check-fmt fmt lint spelling typecheck test

MAKEFLAGS += --no-print-directory

UV := $(shell command -v uvx 2>/dev/null)
TYPOS_VERSION ?= 1.48.0
TYPOS := uv tool run typos@$(TYPOS_VERSION)
PYTEST_DEPS = --with hypothesis --with pytest-copier --with pyyaml
MYPY_DEPS = $(PYTEST_DEPS) --with types-PyYAML
REQUIRE_UVX = @if [ -z "$(strip $(UV))" ]; then echo "uvx is required to run template tests. Install uv from https://docs.astral.sh/uv/getting-started/installation/" >&2; exit 1; fi

test: ## Run template tests
	$(REQUIRE_UVX)
	$(UV) $(PYTEST_DEPS) pytest tests/

check-fmt: ## Verify parent Python formatting
	$(REQUIRE_UVX)
	$(UV) --with ruff ruff format --check tests/ scripts/

fmt: ## Format parent tests and scripts
	$(REQUIRE_UVX)
	$(UV) --with ruff ruff format tests/ scripts/

lint: yamllint actionlint ## Lint parent tests, scripts, YAML, and workflows
	$(REQUIRE_UVX)
	$(UV) --with ruff ruff check tests/ scripts/

typecheck: ## Type-check parent Python tests
	$(REQUIRE_UVX)
	$(UV) --with mypy $(MYPY_DEPS) mypy tests/

spelling: ## Enforce en-GB-oxendict spelling in parent and template prose
	uv run scripts/generate_typos_config.py
	find . -type f \( -name '*.md' -o -name '*.md.jinja' \) -not -path './.git/*' -print0 | \
		xargs -0 $(TYPOS) --config typos.toml --force-exclude

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?##' $(MAKEFILE_LIST) | \
	awk 'BEGIN {FS=":.*?## "; printf "Available targets:\n"} {printf "  %-15s %s\n", $$1, $$2}'

YAMLLINT ?= yamllint
ACTIONLINT ?= actionlint

# yamllint reads `.yamllint.yml`, which extends `.yamllint-estate.yml`, and
# resolves that path against the working directory, so it runs from the root.
.PHONY: yamllint actionlint
yamllint: ## Lint every tracked YAML file strictly
	git ls-files --cached -- '*.yml' '*.yaml' >/dev/null
	git ls-files -z '*.yml' '*.yaml' | xargs -0 -r $(YAMLLINT) --strict --

actionlint: ## Lint the GitHub Actions workflows, including their shell scripts
	$(ACTIONLINT)
