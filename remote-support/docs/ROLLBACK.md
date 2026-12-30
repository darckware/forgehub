# Procedimentos de Rollback — Remote Support Installer v1.0.0

Antes de modificar configurações do sistema, os instaladores gravam automaticamente um snapshot de backup:
- **Windows:** `C:\ProgramData\Darckware\RemoteSupport\latest-backup.json`
- **Linux:** `/var/backups/darckware-remote-support/latest/`

Os scripts de rollback são **conservadores por padrão**: revertem as regras de firewall e configurações de shell criadas pelo instalador sem remover usuários pré-existentes nem desconectar uma máquina sem autorização explícita.

---

## Rollback no Windows

Execute no **PowerShell como Administrador**:

### Reversão padrão (firewall + `DefaultShell` do OpenSSH)
```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Temp\rollback-windows.ps1"
```

### Reversão completa opcional (também remove `darckware` se criado pelo instalador e desconecta Tailscale)
```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Temp\rollback-windows.ps1" -RemoveUser -LogoutTailscale
```

O que o rollback faz:
1. Remove a regra de firewall `Darckware-SSH-Tailscale`.
2. Reabilita `OpenSSH-Server-In-TCP` caso estivesse habilitada antes da instalação (segundo o backup).
3. Restaura `HKLM:\SOFTWARE\OpenSSH\DefaultShell` para o valor anterior (ou remove a propriedade se não existia).
4. Com `-RemoveUser`: remove `darckware` **somente** se o backup confirmar que o usuário não existia antes.
5. Com `-LogoutTailscale`: executa `tailscale logout`.

---

## Rollback no Linux

Execute como `root` ou com `sudo`:

### Reversão padrão (regras de firewall criadas pelo instalador)
```bash
sudo bash /tmp/rollback-linux.sh
```

### Reversão completa opcional
```bash
sudo bash /tmp/rollback-linux.sh --remove-user --logout-tailscale
```

O que o rollback faz:
1. Remove apenas as regras criadas pelo instalador no gerenciador detectado (`ufw`, `firewalld`, tabela dedicada `nftables darckware_remote_support` ou regra marcada `Darckware-SSH-Tailscale` no `iptables`), sem dar flush nas demais regras do host.
2. Com `--remove-user`: remove `darckware` **somente** se o backup confirmar que a conta foi criada pelo instalador.
3. Com `--logout-tailscale`: executa `tailscale logout`.
