# Política e Arquitetura de Segurança — Remote Support Installer v1.0.0

## Princípios de proteção de credenciais

1. **Zero segredos no código-fonte:** nenhuma Auth Key, senha ou chave privada existe nos instaladores versionados.
2. **Entrada protegida:** no modo interativo, a Auth Key e a senha do usuário `darckware` são lidas sem eco (`Read-Host -AsSecureString` no Windows; `read -r -s` no Linux).
3. **Política de complexidade de senha:** ao criar uma nova conta `darckware`, o instalador exige mínimo de 12 caracteres com maiúscula, minúscula, dígito e símbolo.
4. **Preservação de credenciais existentes:** se a conta `darckware` já existir, o instalador valida os privilégios administrativos mas **não** redefine a senha automaticamente.
5. **Logs e relatórios sanitizados:** nenhuma credencial é gravada em stdout, stderr, relatório final ou arquivos de log. As funções de log aplicam redação defensiva sobre tokens `tskey-*` e segredos em memória.
6. **Limpeza de memória e temporários:** variáveis sensíveis e arquivos temporários são limpos em bloco `finally` (Windows) e `trap EXIT INT TERM` (Linux). No Linux, a senha é enviada ao `chpasswd` exclusivamente por `stdin` (nunca em argumentos de processo).
7. **Proteção de arquivos de estado:**
   - Windows: `%ProgramData%\Darckware\RemoteSupport\` recebe ACL restrita a Administradores (`S-1-5-32-544`) e `SYSTEM` (`S-1-5-18`).
   - Linux: `/var/log/darckware-remote-support/` e `/var/backups/darckware-remote-support/` recebem permissão `700` e arquivos `600` (`root:root`).

## Cuidados específicos do modo pré-preenchido (ForgeHub)

Quando o operador preenche a Auth Key e/ou a senha no ForgeHub (**Acesso Remoto › Scripts e execuções › Executar**) para enviar um arquivo pronto ao cliente:
- O ForgeHub gera o script **em memória** (`POST /api/v1/host-scripts/{id}:render`), registra o evento na auditoria **sem gravar os segredos** e nunca persiste o texto renderizado em banco.
- O arquivo entregue ao cliente conterá essas credenciais até ser excluído:
  - Utilize sempre **Auth Key de uso único** (`Reusable = off`) com validade curta e a **tag restrita do cliente**.
  - Envie por canal privado autorizado e **apague o arquivo `.ps1`/`.sh` da máquina do cliente** imediatamente após concluir a instalação.
  - Assim que a máquina aparecer no inventário do ForgeHub, recomenda-se executar **Configurar acesso** para provisionar a chave SSH única gerenciada pelo **ForgeVault** e rotacionar a senha inicial.

## Controle de acesso, isolamento e firewall

- **Canal único:** o acesso administrativo ocorre pela rede privada **Tailscale**, governada pelas **tags**, **ACLs** e **Grants** centralizados da Tailnet. O firewall local complementa, mas **não substitui**, as políticas da Tailnet.
- **Windows:**
  - Instala o MSI oficial do Tailscale somente após validar assinatura Authenticode (`Status = Valid` e fabricante `Tailscale Inc.`).
  - Cria a regra `Darckware-SSH-Tailscale` restrita a `TCP/22`, interface Tailscale e origem `100.64.0.0/10`.
  - Desabilita a regra genérica `OpenSSH-Server-In-TCP` (com backup) sem desabilitar o Windows Defender Firewall e sem apagar regras administrativas customizadas explícitas.
  - Nunca altera permanentemente a `ExecutionPolicy` do PowerShell.
- **Linux:**
  - Conta `darckware` recebe UID normal (nunca `0`), shell `/bin/bash` e grupo `sudo` (Debian/Ubuntu) ou `wheel` (Rocky/Alma/RHEL), **sem `NOPASSWD`** por padrão.
  - Não habilita `PermitRootLogin yes` no OpenSSH.
  - Configura `ufw`, `firewalld`, `nftables` ou `iptables` na interface `tailscale0` (`100.64.0.0/10`, TCP 22) sem flush indiscriminado e sem desabilitar firewalls ativos.
