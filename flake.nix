{
  description = "VANTIQ — Financial Due Diligence Engine, API (FastAPI), and Analyst Workbench (SolidJS)";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-24.11";
  };

  outputs = { self, nixpkgs }:
    let
      supportedSystems = [ "x86_64-linux" "aarch64-linux" "x86_64-darwin" "aarch64-darwin" ];
      forAllSystems = nixpkgs.lib.genAttrs supportedSystems;
    in
    {
      devShells = forAllSystems (system:
        let
          pkgs = import nixpkgs { inherit system; };
          tesseractWithLangs = pkgs.tesseract.override {
            enableLanguages = [ "fra" "eng" ];
          };
        in
        {
          default = pkgs.mkShell {
            packages = [
              pkgs.python312
              pkgs.python312Packages.pip
              pkgs.python312Packages.virtualenv
              pkgs.ruff
              pkgs.nodejs_22
              tesseractWithLangs
            ];

            shellHook = ''
              echo "VANTIQ dev shell ready (Python $(python3 --version | cut -d' ' -f2), Node $(node --version), Tesseract $(tesseract --version | head -n1))"
              echo "  Backend API : VANTIQ_LLM_PROVIDER=deterministic .venv/bin/uvicorn vantiq_api.main:app --host 127.0.0.1 --port 8000"
              echo "  Web UI      : cd web && npm run dev"
              echo "  Tests       : .venv/bin/python -m pytest --ignore=archive -p no:cacheprovider -q && (cd web && npm test)"
            '';
          };
        }
      );

      apps = forAllSystems (system:
        let
          pkgs = import nixpkgs { inherit system; };
          mkApp = name: script: {
            type = "app";
            program = "${pkgs.writeShellScriptBin name script}/bin/${name}";
          };
        in
        {
          default = mkApp "vantiq-start" ''
            set -euo pipefail
            export VANTIQ_LLM_PROVIDER="''${VANTIQ_LLM_PROVIDER:-deterministic}"
            echo "Démarrage de VANTIQ (provider: $VANTIQ_LLM_PROVIDER)..."
            .venv/bin/uvicorn vantiq_api.main:app --host 127.0.0.1 --port 8000 &
            API_PID=$!
            trap 'kill "$API_PID" 2>/dev/null || true' EXIT INT TERM
            echo "API prête sur http://127.0.0.1:8000  |  Interface web sur http://127.0.0.1:5173"
            cd web
            ${pkgs.nodejs_22}/bin/npm run dev
          '';

          api = mkApp "vantiq-api" ''
            set -euo pipefail
            export VANTIQ_LLM_PROVIDER="''${VANTIQ_LLM_PROVIDER:-deterministic}"
            exec .venv/bin/uvicorn vantiq_api.main:app --host 127.0.0.1 --port 8000
          '';

          web = mkApp "vantiq-web" ''
            set -euo pipefail
            cd web
            exec ${pkgs.nodejs_22}/bin/npm run dev
          '';

          test-backend = mkApp "vantiq-test-backend" ''
            set -euo pipefail
            .venv/bin/ruff check .
            .venv/bin/python -m pytest --ignore=archive -p no:cacheprovider -q
          '';

          test-frontend = mkApp "vantiq-test-frontend" ''
            set -euo pipefail
            cd web
            ${pkgs.nodejs_22}/bin/npm test
            ${pkgs.nodejs_22}/bin/npm run build
          '';
        }
      );
    };
}
