class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/refs/tags/cli-v0.5.29.tar.gz"
  sha256 "14a6dd91ce55f3278682f60816a45e9eccf004c963abbc14b1aff8a88873dc28"
  version "0.5.29"
  license "Apache-2.0"

  def install
    libexec.install "atom_client.py", "local_skills.py", "motion_image.py", "newsletter_storyboard.py", "media_scene.py", "media_render.py"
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
