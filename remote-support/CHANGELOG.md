# Changelog — ForgeHub Remote Support Installer

Todas as alterações relevantes nos instaladores de suporte remoto da Darckware são registradas neste arquivo seguindo versionamento semântico (`MAJOR.MINOR.PATCH`).

## [1.0.0] — 2026-12-29

### Adicionado
- **Instalador Windows (`install-windows.ps1`):**
  - Download oficial do Tailscale MSI (`pkgs.tailscale.com`) com validação de assinatura Authenticode (`Tailscale Inc.`), sem dependência do Winget.
  - Modo `Unattended` (`--unattended=true`), inicialização automática e preservação de tags da Auth Key.
  - Detecção e tratamento seguro do conflito `401 Unauthorized: Tailscale already in use by another Windows user` (validando que a sessão não depende do próprio Tailscale e nunca encerrando sessões do Windows).
  - Instalação nativa do OpenSSH Server e OpenSSH Client, serviço `sshd` automático e validação da porta TCP 22.
  - Criação/validação idempotente do usuário local `darckware` no grupo Administradores via SID `S-1-5-32-544` (preservando senha caso o usuário já exista).
  - Configuração e validação do PowerShell como `DefaultShell` do OpenSSH.
  - Regra de firewall `Darckware-SSH-Tailscale` restrita à interface Tailscale e origem `100.64.0.0/10`, desabilitando `OpenSSH-Server-In-TCP` com backup prévio.
- **Instalador Linux (`install-linux.sh`):**
  - Suporte a Ubuntu, Debian, Rocky Linux, AlmaLinux e RHEL com detecção automática de distro e gerenciador (`apt`, `dnf`, `yum`).
  - Instalação oficial do Tailscale, serviço `tailscaled` automático e validação de IPv4/tags.
  - Instalação de OpenSSH Server e Client, serviço `ssh`/`sshd` automático e validação da porta TCP 22.
  - Criação/validação idempotente do usuário `darckware` (`/home/darckware`, `/bin/bash`, grupos `sudo`/`wheel`, sem UID 0 e sem `NOPASSWD`, preservando credenciais se já existir).
  - Detecção e configuração segura de firewall (`ufw`, `firewalld`, `nftables`, `iptables`) liberando TCP 22 em `tailscale0` sem flush indiscriminado.
- **Modo híbrido:** funciona tanto com entrada interativa mascarada quanto pré-preenchido via ForgeHub Acesso Remoto (sem precisar informar a máquina).
- **Backup, rollback e integridade:** scripts `rollback-windows.ps1` e `rollback-linux.sh`, arquivo `checksums.sha256` e documentação operacional completa.
