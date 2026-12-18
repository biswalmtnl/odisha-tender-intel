.PHONY: up down logs backup
up:
	docker compose up -d --build
down:
	docker compose down
logs:
	docker compose logs -f app
backup:
	docker compose exec -T db pg_dump -U tender tenders > backup_$$(date +%F).sql
