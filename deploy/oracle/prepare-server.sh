#!/usr/bin/env bash
set -euo pipefail

if [[ "$(id -u)" != 0 ]]; then
  printf 'Run with sudo.\n' >&2
  exit 1
fi

case "$(uname -m)" in
  aarch64) node_arch=arm64 ;;
  x86_64) node_arch=x64 ;;
  *) printf 'Unsupported CPU architecture\n' >&2; exit 1 ;;
esac

node_download=$(mktemp -d)
trap 'rm -rf "$node_download"' EXIT
cd "$node_download"
curl --fail --silent --show-error --location https://nodejs.org/dist/latest-v24.x/SHASUMS256.txt -o SHASUMS256.txt
node_archive=$(awk -v suffix="-linux-${node_arch}.tar.xz" 'substr($2,length($2)-length(suffix)+1)==suffix {print $2}' SHASUMS256.txt)
[[ -n "$node_archive" && "$node_archive" != *$'\n'* ]]
curl --fail --silent --show-error --location "https://nodejs.org/dist/latest-v24.x/$node_archive" -o "$node_archive"
awk -v file="$node_archive" '$2==file' SHASUMS256.txt | sha256sum --check -
tar -xJf "$node_archive" -C /usr/local --strip-components=1
/usr/local/bin/node --version

getent passwd glucotwin >/dev/null || useradd --system --user-group --home-dir /opt/glucotwin --shell /usr/sbin/nologin glucotwin
install -d -m 755 /opt/glucotwin
install -d -m 700 /etc/glucotwin /var/backups/glucotwin

if [[ ! -d /opt/glucotwin/source/.git ]]; then
  git clone --depth 1 https://github.com/mariamabdelazim1/GlucoTwin_New.git /opt/glucotwin/source
fi
cd /opt/glucotwin/source
# Install as the unprivileged application user and do not execute dependency hooks.
chown -R glucotwin:glucotwin /opt/glucotwin/source
runuser -u glucotwin -- /usr/local/bin/npm ci --omit=dev --workspace services/api --ignore-scripts --cache /tmp/glucotwin-npm-cache
chown -R root:glucotwin /opt/glucotwin/source
chmod -R o-rwx /opt/glucotwin/source
git -c safe.directory=/opt/glucotwin/source rev-parse HEAD
