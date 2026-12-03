# Belfry local stack. See infra/README.md.
COMPOSE := docker compose -f infra/docker-compose.yml

.PHONY: up up-app build-keycast bootstrap smoke down logs test-onboarding secrets

infra/.env:
	infra/scripts/gen-secrets.sh

secrets: ## (re)generate infra/.env, infra/secrets/ and the Keycast master key (keeps existing files)
	infra/scripts/gen-secrets.sh

up: infra/.env ## start postgres, authentik, keycast, relay (not the onboarding service)
	$(COMPOSE) up -d

up-app: infra/.env ## start everything including the onboarding service (needs services/onboarding)
	$(COMPOSE) --profile app --profile osv-apps build onboarding
	$(COMPOSE) --profile app --profile osv-apps up -d

build-keycast: ## build belfry-keycast:local from infra/keycast/build/Dockerfile (about 15 minutes cold)
	$(COMPOSE) build keycast

bootstrap: ## Keycast admin and policy, Authentik's blueprints; writes tokens into infra/secrets/
	infra/scripts/bootstrap.sh

smoke: ## order a free pass, confirm, sign in, relay, door, replays, revoke (needs up-app and bootstrap)
	infra/scripts/smoke.sh

down: ## stop the stack, keep volumes
	$(COMPOSE) --profile app --profile osv-apps down

logs:
	$(COMPOSE) --profile app --profile osv-apps logs -f --tail=100

test-onboarding:
	cd services/onboarding && pytest
