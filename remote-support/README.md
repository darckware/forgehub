# ForgeHub Remote Support Installer v1.0.0

Instaladores padronizados, independentes e idempotentes da **Darckware** para provisionamento de primeiro acesso administrativo em estações de trabalho e servidores **Windows** e **Linux** utilizando **Tailscale** e **OpenSSH**.

## Estrutura

```text
remote-support/
├── installers/
│   ├── windows/install-windows.ps1   # Windows 10/11, Server 2019/2022/2025
│   └── linux/install-linux.sh        # Ubuntu, Debian, Rocky, AlmaLinux, RHEL
├── rollback/
│   ├── rollback-windows.ps1          # Reversão segura (Windows)
│   └── rollback-linux.sh             # Reversão segura (Linux)
├── tests/
│   ├── windows/test-install-windows.ps1
│   └── linux/test-install-linux.sh
├── docs/
│   ├── INSTALLATION.md
│   ├── SECURITY.md
│   ├── TROUBLESHOOTING.md
│   └── ROLLBACK.md
├── checksums.sha256
├── CHANGELOG.md
├── VERSION
└── README.md
```

## Modos de execução (híbrido)

1. **Modo interativo (instalador puro baixado e verificado por SHA-256):** execute como Administrador (Windows) ou `root`/`sudo` (Linux) e informe apenas a **Auth Key do Tailscale** e a **senha do usuário `darckware`** com entrada mascarada no terminal.
2. **Modo pré-preenchido (gerado pelo ForgeHub em Acesso Remoto sem informar máquina):** em **Acesso Remoto › Scripts e execuções › Executar**, selecione `Suporte Remoto — Primeiro Acesso`, informe a Auth Key e a senha e clique em **Baixar arquivo** (`.ps1`/`.sh`) ou **Copiar script** para enviar ao cliente executar.

## Independência

A versão `1.0.0` funciona integralmente sem dependência de ForgeHub, ForgeAuth ou ForgeVault. Após o ingresso na Tailnet, a máquina pode ser vinculada ao inventário do ForgeHub para rotação de chaves SSH e gestão centralizada.

## Documentação

- [Instruções de Instalação](docs/INSTALLATION.md)
- [Política e Arquitetura de Segurança](docs/SECURITY.md)
- [Troubleshooting (incluindo erro 401 do Tailscale)](docs/TROUBLESHOOTING.md)
- [Procedimentos de Rollback](docs/ROLLBACK.md)
- [Histórico de Versões](CHANGELOG.md)
