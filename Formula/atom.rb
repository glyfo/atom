class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/refs/tags/cli-v0.5.3.tar.gz"
  sha256 "1d713923516ebe7a65e21593c8bdd205ce96768fa72b23cc146a8c20e0ff3c13"
  version "0.5.3"
  license "MIT"

  def install
    libexec.install "atom_client.py"
    chmod 0755, libexec/"atom_client.py"
    (bin/"atom").write <<~SH
      #!/bin/sh
      exec /usr/bin/env python3 "#{libexec}/atom_client.py" "$@"
    SH
    chmod 0755, bin/"atom"
  end

  test do
    assert_match "connect", shell_output("#{bin}/atom --help")
  end
end
