#!/usr/bin/env bash
set -euo pipefail
# Add only the public web ports. Preserve all existing SSH and OCI metadata rules.
iptables -C INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT 2>/dev/null ||
  iptables -I INPUT 1 -p tcp -m multiport --dports 80,443 -j ACCEPT
