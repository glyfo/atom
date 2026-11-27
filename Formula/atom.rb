class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/0f1131dd36b052edec9ad37ff81efd0bf469ab24.tar.gz"
  sha256 "f55833e57c1b93da021ff9a265a874c615f64dc1fa0896cda0f15635b7304896"
  version "0.1.1"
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
