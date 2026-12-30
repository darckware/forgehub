# Instruções de Instalação — Remote Support Installer v1.0.0

## Pré-requisitos

1. **Privilégios administrativos:**
   - Windows: PowerShell executado **como Administrador**.
   - Linux: sessão como `root` ou via `sudo`.
2. **Conectividade de saída (HTTPS 443):** acesso a `pkgs.tailscale.com` / `tailscale.com` e repositórios oficiais do sistema operacional.
3. **Credenciais preparadas pelo técnico:**
   - **Auth Key do Tailscale** (`tskey-auth-...`) gerada no painel da Tailscale com a tag apropriada do cliente (ex.: `tag:<cliente>-users` ou `tag:<cliente>-srv`) e preferência por chave de uso único.
   - **Senha forte para o usuário `darckware`:** mínimo 12 caracteres, contendo letra maiúscula, letra minúscula, número e símbolo.

---

## Verificação de integridade (SHA-256)

Antes de executar um instalador puro baixado do ForgeHub, confirme o hash SHA-256 exibido em **Acesso Remoto › Scripts e execuções › Instaladores** (ou em `checksums.sha256`):

### Windows (PowerShell)
```powershell
Get-FileHash .\install-windows.ps1 -Algorithm SHA256
```

### Linux (Bash)
```bash
sha256sum install-linux.sh
```

---

## Execução no Windows

> Recomenda-se sempre executar o arquivo `.ps1` completo em vez de colar comandos multilinha no terminal.

1. Salve `install-windows.ps1` na estação (ex.: `C:\Temp\install-windows.ps1`).
2. Abra o **PowerShell como Administrador**.
3. Execute sem alterar permanentemente a política de execução do Windows:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Temp\install-windows.ps1"
```

4. Se baixou o instalador puro, informe a **Auth Key do Tailscale** e a **senha do usuário `darckware`** (os caracteres não serão exibidos).
5. Se gerou o script pré-preenchido pelo ForgeHub Acesso Remoto, a execução ocorre automaticamente — **apague o arquivo `.ps1` da máquina do cliente após a conclusão**.

---

## Execução no Linux

1. Salve `install-linux.sh` na máquina (ex.: `/tmp/install-linux.sh`).
2. Execute como `root` ou com `sudo`:

```bash
sudo bash /tmp/install-linux.sh
```

3. Se baixou o instalador puro, informe a **Auth Key do Tailscale** e a **senha do usuário `darckware`** (entrada silenciosa).
4. Se gerou o script pré-preenchido pelo ForgeHub, **remova o arquivo após a conclusão**:

```bash
rm -f /tmp/install-linux.sh
```

---

## Validação remota após a instalação

O relatório final diferencia explicitamente a **Validação local** (serviços, porta TCP 22, usuário, shell e firewall locais) da **Validação remota**.

De um dispositivo autorizado na mesma Tailnet (ou via ForgeHub após sincronizar a tailnet), teste o acesso SSH:

```bash
ssh darckware@100.x.x.x
```

- No **Windows**, confirme que o prompt aberto é o **PowerShell** (`PS C:\Users\darckware>`), e não `cmd.exe`.
- No **Linux**, confirme o shell **Bash** e teste a elevação administrativa com `sudo -i`.

---

## Reinstalação (idempotência)

O instalador pode ser executado novamente com segurança:
- Se o **Tailscale** já estiver instalado e em estado `Running`, a sessão atual é preservada.
- Se o usuário **`darckware`** já existir, sua senha atual é preservada e seus privilégios administrativos são validados/corrigidos.
- As regras de firewall e serviços são revalidados sem duplicação.
