# Sourced by the local build scripts. Keep the dedicated signing keychain on
# the search list only for this process's signing work.
keychains() { security list-keychains -d user | sed -e 's/^[[:space:]]*"//' -e 's/"[[:space:]]*$//'; }

set_keychains() {
  set --
  while IFS= read -r kc; do
    [ -n "$kc" ] && set -- "$@" "$kc"
  done
  security list-keychains -d user -s "$@"
}

prepare_local_signing() {
  # Creating the keychain adds it to the list, so save the list first.
  OLD_KCS="$(keychains)"
  trap 'printf "%s\n" "$OLD_KCS" | set_keychains' EXIT
  SIGN_ID="$("$1/local-identity.sh")"
  SIGN_KC="$HOME/Library/Keychains/freefall-signing.keychain-db"
  printf '%s\n%s\n' "$OLD_KCS" "$SIGN_KC" | set_keychains
}
