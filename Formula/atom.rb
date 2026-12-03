class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/refs/tags/cli-v0.5.33.tar.gz"
  sha256 "361af9b8558ea12d0390d03d99188dc1cc7c4a56a14b07c1b420841198f5168c"
  license "Apache-2.0"

  def install
    libexec.install %w[atom_client.py local_skills.py motion_image.py newsletter_storyboard.py
                       media_scene.py media_render.py media_effects.py media_style.py
                       media_style_preview.py scene_assets.py media_audio.py media_review.py media_package.py]
    libexec.install "style_profiles"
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
