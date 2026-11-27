class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/314d3c2.tar.gz"
  sha256 "a537773de3c8a766a55a45a821de7d9bbe09f694c58197c4b439f095e4dbbe2f"
  version "0.1.0"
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
