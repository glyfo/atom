class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/3a52e43a1707dde5486b404a3fb9eaecabaff203.tar.gz"
  sha256 "1e2b5ccadf2c3f2dbba0a7efb665f1bdb589236e010509629d868e66c8256aee"
  version "0.2.0"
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
