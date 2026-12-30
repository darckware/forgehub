# Troubleshooting — Remote Support Installer v1.0.0

## Códigos de saída padronizados

| Código | Causa | Ação recomendada |
|---:|---|---|
| `0` | Sucesso | Prossiga com a validação remota via `ssh darckware@<IP>` |
| `10` | Sem privilégio administrativo / root | Reexecute como Administrador (Windows) ou `sudo bash` (Linux) |
| `15` | SO/arquitetura não suportados ou gerenciador ausente | Verifique a matriz de plataformas suportadas |
| `20` | Auth Key inválida ou senha fora da política | Use `tskey-...` válido e senha com 12+ caracteres (maiúscula, minúscula, número, símbolo) |
| `30` | Falha ao instalar, iniciar ou autenticar Tailscale | Verifique conectividade HTTPS 443, validade da Auth Key e logs |
| `31` | Conflito de sessão Tailscale (`401 Unauthorized`) persistente | Veja a seção específica abaixo |
| `40` | Falha no OpenSSH Server/Client ou porta TCP 22 | Verifique serviços `sshd`/`ssh`, Windows Update/WSUS (Windows) ou repositórios (Linux) |
| `50` | Falha ao criar/validar usuário `darckware` ou grupo admin | Verifique políticas locais/GPO de senha ou bloqueio de contas |
| `60` | Falha ao configurar/validar firewall | Consulte regras ativas e logs do firewall |
| `70` | Falha em `DefaultShell` ou validação pós-instalação | Verifique `HKLM:\SOFTWARE\OpenSSH` (Windows) ou `systemctl is-enabled` (Linux) |

---

## Erro `401 Unauthorized: Tailscale already in use by another Windows user`

### Sintoma
Ao executar `tailscale up` no Windows, o daemon retorna:
```text
401 Unauthorized: Tailscale already in use by another Windows user
```
Isso ocorre quando outro usuário do Windows conectou o Tailscale anteriormente pela bandeja (`tailscale-ipn`), deixando o daemon vinculado àquela sessão.

### Como o instalador trata automaticamente
1. Primeiro verifica se a sessão atual **não depende da própria rede Tailscale** (SSH/RDP ativo via `100.64.0.0/10`), para evitar derrubar o acesso remoto do operador.
2. Quando é seguro prosseguir, o instalador executa automaticamente (sem encerrar sessões de usuários Windows):
   - Interrompe o serviço `Tailscale`;
   - Encerra o processo `tailscale-ipn`;
   - Define o serviço `Tailscale` como inicialização `Automatic`;
   - Inicia novamente o serviço e aguarda sua estabilização;
   - Reexecuta `tailscale up --auth-key=... --unattended=true`.
3. Se o erro persistir (ou se a sessão atual depender do Tailscale), o instalador encerra com código **`31`** e orienta executar o procedimento presencialmente ou a partir da sessão do usuário Windows proprietário do Tailscale.

---

## Windows: falha ao instalar `OpenSSH.Server` via `Add-WindowsCapability`

- Em ambientes corporativos com **WSUS** bloqueando Features on Demand, `Add-WindowsCapability` pode falhar com erro `0x800f0954`.
- Alternativa: confirme conectividade com Windows Update ou instale previamente o pacote oficial Win32-OpenSSH MSI e reexecute `install-windows.ps1` (ele detectará o serviço `sshd` existente e concluirá as demais etapas).

## SSH conecta, mas não alcança pela Tailnet

1. Confirme no painel da Tailscale se a máquina foi **aprovada** (caso `Device approval` esteja ativo e a Auth Key não seja pré-aprovada).
2. Confirme se a máquina recebeu a **tag correta** (`Tags` no relatório final) e se a **ACL/Grant** da Tailnet autoriza acesso TCP/22 do servidor/técnico para essa tag.
3. No Windows, confirme que a regra `Darckware-SSH-Tailscale` está ativa e vinculada à interface Tailscale.
4. No Linux, valide `sudo ss -ltnp | grep :22` e o estado do firewall ativo (`ufw status`, `firewall-cmd --list-all`, `nft list ruleset` ou `iptables -S INPUT`).

## Localização dos logs (sem credenciais)

- **Windows:** `C:\ProgramData\Darckware\RemoteSupport\install-*.log`
- **Linux:** `/var/log/darckware-remote-support/install-*.log`
