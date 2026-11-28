#!/bin/bash
# Install a Gentoo-themed bash color scheme: colored prompt, colored ls/git/grep.
# Gentoo official palette: purple #54487A / #6E56AF, green #73D216, red #D9534F, grey #DDDAEC.
set -euo pipefail

cat > /etc/bash.bashrc <<'BASHRC'
# Gentoo color bash scheme
# Prompt layout: purple user@host, green pwd on success (red on failure), green $.
__gentoo_prompt() {
    local exit_code=$?
    local PURPLE_FG=$'\e[38;2;109;86;175m'
    local GREEN_FG=$'\e[38;2;115;210;22m'
    local RED_FG=$'\e[38;2;217;83;79m'
    local RESET=$'\e[0m'
    local pwd_color="$GREEN_FG"
    [[ $exit_code -ne 0 ]] && pwd_color="$RED_FG"
    PS1="\[${PURPLE_FG}\]\u@\h\[${RESET}\] \[${pwd_color}\]\w\[${RESET}\] \[${pwd_color}\]\$\[${RESET}\] "
}
PROMPT_COMMAND="__gentoo_prompt${PROMPT_COMMAND:+;$PROMPT_COMMAND}"
export GREP_COLORS="ms=38;2;115;210;22:mc=38;2;115;210;22:sl=38;2;115;210;22:cs=38;2;109;86;175"
export LS_COLORS="di=1;38;2;115;210;22:ln=38;2;147;138;217:so=38;2;147;138;217:pi=38;2;217;83;79:ex=1;38;2;115;210;22:bd=38;2;109;86;175:cd=38;2;109;86;175:su=38;2;221;218;236:sg=38;2;221;218;236:tw=38;2;147;138;217:ow=38;2;109;86;175"
export GIT_PS1_SHOWDIRTYSTATE=1
export GIT_PS1_SHOWSTASHSTATE=1
export GIT_PS1_SHOWUPSTREAM="auto"
alias ls='ls --color=auto'
alias grep='grep --color=auto'
alias diff='diff --color=auto'
alias ip='ip --color=auto'
alias neofetch='fastfetch'
alias quickfetch='fastfetch'
BASHRC

# Ensure the default user's .bashrc (and any root shell) also sources the system scheme
# if it doesn't already (Arch's default shell config sources /etc/bash.bashrc).
for rc in /home/regicide/.bashrc /root/.bashrc; do
    if [[ -f "$rc" ]] && ! grep -q "/etc/bash.bashrc" "$rc"; then
        printf '\n# Gentoo color scheme\n[[ -f /etc/bash.bashrc ]] && source /etc/bash.bashrc\n' >> "$rc"
    fi
done

echo "Gentoo bash scheme written to /etc/bash.bashrc"
