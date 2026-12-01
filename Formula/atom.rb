class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/refs/tags/cli-v0.5.25.tar.gz"
  sha256 "9f9d6354d660f690900b3a499b6bacb5294d3ee240e501f1fecbb85e96f5e26e"
  version "0.5.25"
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
