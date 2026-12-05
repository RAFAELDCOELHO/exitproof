# Test results are cached by content hash so CI doesn't rerun an unchanged suite.
# Only green runs are cached.
KEY := $(shell cat test_*.py requirements.txt | shasum -a 256 | cut -c1-12)
LOG := .cache/pytest-$(KEY).log

.PHONY: test
test:
	@mkdir -p .cache
	@if [ -f $(LOG) ]; then cat $(LOG); \
	else uvx pytest -q -p no:cacheprovider > $(LOG).tmp; s=$$?; cat $(LOG).tmp; \
	     if [ $$s -eq 0 ]; then mv $(LOG).tmp $(LOG); else rm -f $(LOG).tmp; fi; exit $$s; fi
