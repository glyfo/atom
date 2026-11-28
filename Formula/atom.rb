class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/2c81bbd1529ccf3c2befa8a9c6d648e286a98d74.tar.gz"
  sha256 "0898cb1e4e3e7e49165ddb80fe6d050cee64a20c2efe50f9242615b63742e14e"
  version "0.1.6"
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
