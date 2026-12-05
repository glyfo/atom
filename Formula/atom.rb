class Atom < Formula
  desc "Mac client for a remote Atom inference node"
  homepage "https://github.com/glyfo/atom"
  url "https://github.com/glyfo/atom/archive/refs/tags/cli-v0.5.38.tar.gz"
  sha256 "84cb5a9085429a3ac0e0f1ed18587a1617e5297e492796f18ea45e4e2059d93e"
  license "Apache-2.0"
  def install
    libexec.install %w[atom_client.py atom_skill_registry.py brand_factory.py local_skills.py media_profiles.py motion_image.py
                       newsletter_storyboard.py media_motion.py media_scene.py media_render.py media_effects.py
                       media_style.py media_style_preview.py scene_assets.py media_audio.py
                       media_tts.py media_quality.py media_hyperframes.py media_review.py
                       media_package.py voice_runtime.py]
    libexec.install %w[artifacts factory_bindings factory_runtime factories hyperframes schemas skills style_profiles voice]
    node = which("node")
    raise "Atom CLI requires Node.js 22.19 or later in PATH for HyperFrames." unless node
    node_version = Utils.safe_popen_read(node, "--version").delete_prefix("v").split(".").map(&:to_i)
    raise "Atom CLI requires Node.js 22.19 or later for HyperFrames; found #{node_version.join('.')}" unless node_version[0] == 22 && node_version[1] && node_version[1] >= 19
    ENV.prepend_path "PATH", File.dirname(node)
    ENV["HYPERFRAMES_NO_TELEMETRY"] = "1"
    system "npm", "ci", "--prefix", libexec/"hyperframes"
    system "#{libexec}/hyperframes/node_modules/.bin/hyperframes", "browser", "ensure"
    chmod 0755, libexec/"atom_client.py"
    (bin/"atom").write <<~SH
      #!/bin/sh
      exec /usr/bin/env python3 "#{libexec}/atom_client.py" "$@"
    SH
    chmod 0755, bin/"atom"
  end

  test do
    assert_match "connect", shell_output("#{bin}/atom --help")
    assert_match "atom-cli 0.5.38", shell_output("#{bin}/atom --version")
    assert_match "tts:", shell_output("#{bin}/atom voice status")
  end
end
