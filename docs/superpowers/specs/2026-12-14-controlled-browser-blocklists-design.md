# Design Spec: Navegador Controlado — Listas Negras (Feeds + .txt), Auto-Update, Tela Cheia e Cabeçalho por Ícones

- **Data:** 2026-12-14
- **Branch:** `feat/controlled-browser-blocklists`
- **Escopo:**
  1. Corrigir `PUT /api/v1/controlled-browser/policy` (retornar `available_agents` + aceitar domínios internos e IPs/CIDRs em `blocked_domains`).
  2. Adicionar catálogo de 8 listas negras públicas de segurança/ameaças (URLhaus, Phishing Army, OpenPhish, Feodo Tracker, Spamhaus DROP, FireHOL Level 1, Blocklist.de, IPsum Level 3) com atualização automática configurável (`6h`/`12h`/`24h`) e sincronização manual.
  3. Permitir upload de listas negras próprias em arquivo `.txt` (1 domínio, URL, IP ou CIDR por linha; ignora linhas vazias e comentários `#`, `;`, `!`; suporta formato `hosts`).
  4. Sincronizar snapshot compilado de domínios e IPs/CIDRs bloqueados com o `host-bridge` (`POST /v1/controlled-browser/blocklists/sync`), persistido em disco e checado em O(1) (domínios) + DNS/CIDR (IPs) em `check_controlled_url`.
  5. Reestruturar cabeçalho da página para botões compactos somente com ícones e rótulos (`Atualizar`, `Kill-switch`, `Tela cheia`), adicionar modo Tela Cheia para toda a área reservada do módulo (`Esc` para sair) e botão `×` no banner de erro.

## 1. Modelo de Dados (Migration `d1e2f3a4b5c6` a partir de `c0d1e2f3a4b5`)

- `company.controlled_browser_policy`:
  - `blocklist_auto_update BOOLEAN NOT NULL DEFAULT true`
  - `blocklist_update_interval_hours INTEGER NOT NULL DEFAULT 12`
- `company.controlled_browser_blocklists`:
  - `id UUID PRIMARY KEY`
  - `slug VARCHAR(120) UNIQUE NOT NULL`
  - `name VARCHAR(200) NOT NULL`
  - `category VARCHAR(32) NOT NULL DEFAULT 'mixed'` (`domains` | `ips` | `mixed`)
  - `source_type VARCHAR(32) NOT NULL` (`feed` | `custom_txt`)
  - `source_url TEXT NULL`
  - `enabled BOOLEAN NOT NULL DEFAULT true`
  - `domains JSONB NOT NULL DEFAULT '[]'`
  - `ip_cidrs JSONB NOT NULL DEFAULT '[]'`
  - `domains_count INTEGER NOT NULL DEFAULT 0`
  - `ips_count INTEGER NOT NULL DEFAULT 0`
  - `last_synced_at TIMESTAMPTZ NULL`
  - `last_error TEXT NULL`
  - `created_at TIMESTAMPTZ NOT NULL`, `updated_at TIMESTAMPTZ NOT NULL`

## 2. Catálogo Padrão (Seed Idempotente)

1. `urlhaus-domains` — URLhaus Malware Domains (`https://malware-filter.gitlab.io/malware-filter/urlhaus-filter-domains.txt`)
2. `phishing-army` — Phishing Army (`https://phishing.army/download/phishing_army_blocklist.txt`)
3. `openphish` — OpenPhish Feed (`https://openphish.com/feed.txt`)
4. `feodo-tracker-ips` — Feodo Tracker C2 IPs (`https://feodotracker.abuse.ch/downloads/ipblocklist.txt`)
5. `spamhaus-drop` — Spamhaus DROP CIDRs (`https://www.spamhaus.org/drop/drop.txt`)
6. `firehol-level1` — FireHOL Level 1 (`https://raw.githubusercontent.com/firehol/blocklist-ipsets/master/firehol_level1.netset`)
7. `blocklist-de-all` — Blocklist.de Attacks (`https://lists.blocklist.de/lists/all.txt`)
8. `ipsum-level3` — IPsum Level 3 (`https://raw.githubusercontent.com/stamparm/ipsum/master/levels/3.txt`)

## 3. Enforcement no `host-bridge`

- `POST /v1/controlled-browser/blocklists/sync`: recebe `{domains: list[str], ip_cidrs: list[str]}`, atualiza cache em memória (`frozenset[str]` de domínios, `frozenset[IP]` de IPs únicos, `tuple[IPNetwork]` de redes CIDR) e grava em `/root/.forgehub/controlled-browser-blocklists.json`.
- `check_controlled_url()`: bloqueia se o host casar com `blocked_hosts` (manuais + snapshot) ou se qualquer IP resolvido via DNS casar com `blocked_ips` / `blocked_networks`.
