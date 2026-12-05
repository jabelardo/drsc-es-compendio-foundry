# Compendio del DR del Sistema Cypher en Español para Foundry VTT

Este es un módulo para su uso en conjunción con el [Cypher System game system for Foundry VTT](https://foundryvtt.com/packages/cyphersystem/). Este módulo expande el sistema de juego Cypher con compendios con material del Documento de Referencia del Sistema Cypher en Español. Con su uso junto con el [DRSC-ES](https://jabelardo.github.io/drsc-es/DRSC-ES.html) es sencillo crear un personaje con sólo arrastrar y soltar, además de facilitar el trabajo del DJ.

Ten en cuenta que los compendios, especialmente el de capacidades, contienen un gran número de ítems. No es aconsejable importar todo a un mundo, ya que afectaría al rendimiento e incluso podría provocar cuelgues de Foundry. Importa sólo lo que realmente necesites. En la mayoría de los casos, no es necesario importar nada.

En este compendio he reunído una serie de recursos derivados, inspirados y/o adaptados de otros módulos de la comunidad de Cypher en Foundry VTT en ingles para hacer una solución "todo en uno" en español y con ello facilitar mi trabajo y el 

Se incluyen elementos adicionales para los descripores, tipos, rasgos y aspectos para la creación de personajes que funcionan con la [Linking and Creation Tool](https://github.com/NiceTSY/nice-cypher-add-ons#creation-tool) del módulo [Nice(TSY) Cypher Add-Ons](https://github.com/NiceTSY/nice-cypher-add-ons).


## Contenido

Desde la versión 2.0 los compendios se generan a partir de dos fuentes:

- **El [Cypher SRD Compendium](https://github.com/mrkwnzl/cyphersystem-compendium) en inglés**, en la versión fijada en `build/config.json`. De ahí salen los documentos, sus ids, sus datos de juego y la organización de los compendios.
- **El [DRSC-ES](https://jabelardo.github.io/drsc-es/DRSC-ES.html)**, que pone los nombres y los textos en español:
  - Capacidades, trucos, mutaciones, cyphers, artefactos, criaturas y PNJs se emparejan con su entrada de DRSC-ES por el nombre inglés que DRSC-ES da entre corchetes.
  - El equipo, las habilidades, los vehículos, las tablas aleatorias y las carpetas se traducen en las tablas de `build/datos/traducciones/`. Sus textos también salen de DRSC-ES.
  - Los diarios de reglas son los capítulos de DRSC-ES: una entrada por capítulo y una página por sección. Las referencias internas de DRSC-ES son enlaces a los documentos y a las páginas.
  - Los tipos, aspectos, descriptores y rasgos para la creación de personajes también se generan desde DRSC-ES.

Los retratos de criaturas del módulo inglés son arte de Monte Cook Games con licencia sólo para ese módulo. Por eso las criaturas y los PNJs usan los tokens genéricos de su tipo.

## Actualizar el módulo

Esto es para quien mantiene el módulo. Hace falta Python 3.8 o posterior, Node.js 18 o posterior y git.

```sh
build/build.sh                       # regenera src/ y packs/
build/build.sh --actualizar-tablas   # además sincroniza las tablas con la versión inglesa
python3 build/comprobar_tablas.py    # revisa las tablas de traducción
```

- **DRSC-ES:** `build.sh` usa `../drsc-es/DRSC-ES.html` si existe; si no, descarga la versión publicada. Con `--drsc RUTA` se usa otro archivo.
- **Nueva versión del compendio inglés:**
  1. Cambia `upstream.tag` en `build/config.json`.
  2. Ejecuta `build/build.sh --actualizar-tablas`.
  3. Revisa `build/informe.md`:
     - **Documentos en inglés:** documentos nuevos sin traducir. Rellena su entrada en `build/datos/traducciones/<paquete>.json`; su texto inglés está en `en`. Si el documento existe en DRSC-ES con otro nombre inglés, añádelo a `build/datos/alias.json`.
     - **Traducciones para revisar:** el inglés de esas entradas cambió. Actualiza la traducción y quita `"revisar": true`.
     - **Avisos:** enlaces rotos, variantes sin traducir y paquetes o carpetas sin nombre en español (`build/datos/paquetes.json`, `build/datos/carpetas.json`).
  4. Actualiza la versión en `module.json` y el `CHANGELOG.md`.
- **Datos de `build/datos/`:**
  - `alias.json`: documentos cuyo nombre inglés no coincide con el de DRSC-ES.
  - `variantes.json`: traducción de las variantes entre paréntesis ("Blessing of the Gods (Death/Darkness)").
  - `diarios.json`: qué capítulo de DRSC-ES sustituye a qué diario inglés.
  - `creacion.json`: datos fijos de los tipos.
  - `tokens.json`: token genérico de cada criatura.

`src/` contiene los documentos en JSON que se compilan en `packs/`; no lo edites a mano, porque se regenera en cada compilación.

## Soporte y Comunidad

En [Fountrdy FVTT Español](https://discord.gg/CXn8nzDb) en el canal #cypher-system es donde normalmente se discute sobre el desarrollo del  DRSC y de este módulo. Cualquiera es bienvenido a unirse, ayudar, compartir conocimientos, hacer preguntas, compartir recursos y otras cosas relacionadas con cypher en español.  

Me pueden enviar un mensaje directo en Discord a: @kurviak.

## Licencias

Cypher System material owned by Monte Cook Games is used in accordance with Cypher System Open License.

Images present under the `icons/` directory are distributed under the CC BY 3.0 license.

The software component of this system is distributed under the MIT license.

## Cypher System Open License

Compatible with the Cypher System.

This product is an independent production and is not affiliated with Monte Cook Games, LLC. It is published under the Cypher System Open License, found at http://csol.montecookgames.com.

CYPHER SYSTEM and its logo are trademarks of Monte Cook Games, LLC in the U.S.A. and other countries. All Monte Cook Games characters and character names, and the distinctive likenesses thereof, are trademarks of Monte Cook Games, LLC. 

## Créditos

### Estructura
Este módulo se genera a partir del [Cypher SRD Compendium](https://github.com/mrkwnzl/cyphersystem-compendium) de mrkwnzl: sus documentos, ids, datos de juego y organización.

### Gráficos

Todos los gráficos en `icons/` y `img/tokens` han sido tomados de [game-icons.net](https://game-icons.net) bajo licencia [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).

- [Delapouite](https://delapouite.com/)
- [Lorc](https://lorcblog.blogspot.com/)
- [sbed](http://opengameart.org/content/95-game-icons)
- [Skoll](https://game-icons.net/)

Los tokens de `img/dominio-publico/` (villanas y villanos de los cuentos de hadas) son de Marko Wenzel, hechos con ilustraciones antiguas de dominio público, y están marcados con [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).
