class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/refs/tags/cli-v0.5.35.tar.gz"
  sha256 "d257db6fe57e2ba7405a46078fca235bc88872ceed21529a6545dfda96a1847d"
  license "Apache-2.0"

  def install
    libexec.install %w[atom_client.py atom_skill_registry.py local_skills.py motion_image.py
                       newsletter_storyboard.py media_scene.py media_render.py media_effects.py
                       media_style.py media_style_preview.py scene_assets.py media_audio.py
                       media_tts.py media_quality.py media_remotion.py media_review.py
                       media_package.py voice_runtime.py]
    libexec.install %w[artifacts factory_bindings factory_runtime factories remotion schemas skills style_profiles voice]
    chmod 0755, libexec/"atom_client.py"
    (bin/"atom").write <<~SH
      #!/bin/sh
      exec /usr/bin/env python3 "#{libexec}/atom_client.py" "$@"
    SH
    chmod 0755, bin/"atom"
  end

  test do
    assert_match "connect", shell_output("#{bin}/atom --help")
    assert_match "atom-cli 0.5.35", shell_output("#{bin}/atom --version")
    assert_match "tts:", shell_output("#{bin}/atom voice status")
  end
end
