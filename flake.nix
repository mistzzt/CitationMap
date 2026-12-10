{
  description = "CitationMap development environment";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    systems.url = "github:nix-systems/default";
  };

  outputs = {
    self,
    nixpkgs,
    systems,
  }: let
    forAllSystems = nixpkgs.lib.genAttrs (import systems);
  in {
    devShells = forAllSystems (system: let
      pkgs = nixpkgs.legacyPackages.${system};
    in {
      default = pkgs.mkShell {
        buildInputs = [
          (pkgs.python313.withPackages (ps:
            with ps; [
              geopy
              folium
              tqdm
              selenium
              beautifulsoup4
              pycountry
              pandas
              openai
            ]))
        ];
      };
    });
  };
}
