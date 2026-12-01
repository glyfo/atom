class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/refs/tags/cli-v0.5.26.tar.gz"
  sha256 "efd6252d179dc9cf7a8f4afce65b24f88d9a5ac5e6b1fcb5df3f7df26910faf5"
  version "0.5.26"
  license "Apache-2.0"

  def install
    libexec.install "atom_client.py", "local_skills.py", "motion_image.py"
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
