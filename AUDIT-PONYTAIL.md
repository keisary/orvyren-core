# Audit PONYTAIL — ORVYREN-CORE

## Ce que fait ce dépôt :

Un agent-wallet on-chain de démonstration : il lit un corpus archivistique de prix USDC (mars 2023) et un corpus de chaîne, en tire trois verdicts d'hypothèses (H1/H2/H3), une décision bornée, la fait valider par une politique déterministe (plafonds, allowlist, idempotence), puis un kit de démo signe et vérifie une transaction de test sur Base Sepolia avec un journal chaîné SHA-256 et un dossier de décision re-hachable. Le cœur (`src/orvyren/`, 38 fichiers, ~8 900 lignes) est en stdlib pure ; `eth-account` n'est importé que par `scripts/demo/signer.py`.

**Charge supposée** : un opérateur, un processus, une session de démo à la fois (c'est ce que dit `ARCHITECTURE_V1.md` §1 : monolithe, un worker, SQLite). Rien n'est conçu ni testé pour deux writers concurrents ni pour un service multi-utilisateurs ; je juge l'échelle contre cette hypothèse. Suite mesurée : **423 tests, OK, 4 sautés** (`python -m unittest discover -s tests`), `run_pipeline.py` tourne de bout en bout (vérifié sur une copie dans `/tmp`, sans toucher au dépôt).

**Note de méthode** : `docs/RISKS_XANA.md` contient déjà une revue indépendante de 20 risques (R1–R20 : PIT non branché, paire USDC/USDT traitée comme ancrage absolu, deux parseurs de corpus, compteurs de tests faux, écriture non atomique, etc.). Je ne les répète pas : les constats ci-dessous sont ceux que cette revue ne couvre pas. Chaque constat a été reproduit en exécutant le code, sauf mention contraire.

---

## À corriger

### 1. Un débit supplémentaire du payeur passe la vérification du reçu
`src/orvyren/execution/verify.py:L189-212`, `scripts/demo/verify_receipt.py:L114-121`

**Ce que c'est** : après une transaction, on relit le reçu et on vérifie qu'un `Transfer` du jeton va bien du payeur au destinataire pour le montant autorisé.

**Problème** : quand le reçu contient plusieurs `Transfer` du même jeton, le cœur prend « le meilleur » (`max(decoded, key=...)`) et le kit exige seulement `exact_matches == 1` s'il y a plus d'un log : tout autre débit **du même payeur** est ignoré. Reproduit : un reçu avec `SAFE → réserve 100 USDC` **plus** `SAFE → 0x9999… 900 USDC` rend `ok=True, mismatches=[]` dans les deux vérificateurs (et `log_counts={"token_transfer_logs": 2, "exact_matches": 1}` côté kit). C'est exactement la forme d'une calldata malveillante ou boguée : le transfert autorisé est présent, et l'argent part ailleurs en plus. Le test existant (`tests/test_demo_kit.py:L671-677`) ne couvre qu'un transfert d'un **tiers** (`C → C`), jamais un débit supplémentaire du payeur.

**Correctif** (kit, ~6 lignes ; même idée dans `verify.py` en refusant tout log `from == sender` non exact) :
```python
decoded_logs = [base_verify.decode_transfer(l) for l in token_logs]
extra_debits = [d for d in decoded_logs
                if d["from"] == sender and d["value_base_units"] != amount_base_units]
if extra_debits:
    mismatches.append("EXTRA_DEBIT_FROM_SENDER")
```

**Si on ne le fait pas** : la pièce d'audit qui doit prouver « il n'est parti que 100 USDC » valide un reçu où 1 000 USDC sont partis. C'est le trou le plus coûteux du dépôt, parce qu'il est silencieux et qu'il est dans la seule fonction qui dit « c'est conforme ».

### 2. Le plafond cumulé (R5) ne voit jamais la dépense réelle
`scripts/demo/preflight.py:L155-156`, `src/orvyren/policy/__init__.py:L132-141`

**Ce que c'est** : la politique annonce un plafond cumulé de 300 USDC sur 24 h (règle R5, et le dossier de décision la cite en « conditions » : `decision/engine.py:L277`).

**Problème** : `evaluate()` reçoit `cumulative_spent` en paramètre, mais le seul appelant de production ne le passe pas (`preflight.py:L156` : `evaluate_policy(self.intent, self.policy, now=self.now, seen_intent_ids=seen)`), donc il vaut `0.0` à chaque évaluation. Les seules valeurs non nulles du dépôt sont deux littéraux de démonstration (`demo.py:L865-866`, `150.0` et `250.0`) qui ne viennent d'aucun journal. Conséquence concrète : cinq runs A de 100 USDC dans la même session donnent cinq fois `ALLOW` avec R5 à `0 + 100 <= 300`. Rien ne calcule la somme des montants exécutés des dernières 24 h. Atténuation réelle : le module Zodiac Roles porte une allocation cumulée et le run C4 la fait reverter on-chain — donc l'argent ne part pas — mais la couche qui **prétend** appliquer la règle ne l'applique pas, et le journal de politique l'affirme (`rules_evaluated` R5 « OK »).

**Correctif** : une fonction de 8 lignes qui somme les `INTENT` exécutés du journal dans la fenêtre, branchée dans le preflight :
```python
def spent_last_24h(journal, now):
    cutoff = now - timedelta(hours=24)
    return sum(float(r["payload"]["amount"]) for r in journal._records()
               if r.get("kind") == "OUTCOME" and r["payload"].get("outcome") == "VERIFIED_OK"
               and common.parse_rfc3339(r["ts_utc"]) >= cutoff)
```
puis `evaluate_policy(..., cumulative_spent=spent_last_24h(ctx.journal, self.now))`.

**Si on ne le fait pas** : la règle R5 est décorative ; le jour où la démo tourne sans le module Roles (ou sur une autre chaîne), c'est la chaîne qui est la seule limite, et le dossier affirme le contraire.

### 3. R6 « permission non expirée » est auto-satisfaite : le dossier atteste une permission expirée
`run_execution_demo.py:L46-53` et `:102`

**Ce que c'est** : R6 refuse un intent si `now >= permission_expires_at`.

**Problème** : `build_policy_config(config, clock)` fabrique l'échéance avec **la même horloge gelée** que celle passée en `now` (`expires = clock + ttl`, `evaluate(..., now=clock)`), donc R6 est toujours OK par construction. Preuve mesurée sur le fichier d'évidence régénéré aujourd'hui : `generated_at = 2026-11-21T22:10:46Z` et la règle enregistrée dit `R6-permission: OK, note: 2026-10-15T12:00:00+00:00` — une permission expirée depuis 37 jours, attestée valide. Un lecteur du dossier croit que l'échéance a été contrôlée ; elle ne peut pas échouer.

**Correctif** : échéance issue de la configuration réelle (env/fichier), `now` = horloge murale, et `clock=DEMO_CLOCK` seulement pour la reproductibilité du reste :
```python
policy = build_policy_config(config, now)      # échéance réelle
decision = evaluate(intent, policy, now=now)   # horloge réelle pour R6
```
(ou : garder l'horloge gelée et refuser explicitement de produire de l'évidence « live » quand `clock` est dans le passé).

**Si on ne le fait pas** : la seule règle qui borne la durée d'autonomie du wallet ne peut jamais refuser, et l'artefact publié affirme le contraire de la vérité.

### 4. H1 est déclaré SUPPORTED alors que deux venues dévient, et le dossier se contredit
`src/orvyren/decision/scenarios.py:L398` (`single_venue_alert`), `:407` (`support_met`), `decision/engine.py:L156`

**Ce que c'est** : le critère de soutien de H1 est gelé ainsi : « a >1.0% deviation on **a single** independent venue while the aggregator stays within 0.5% of peg, and a return within 0.1% in less than 12 h » (`scenarios.py:L455-458`).

**Problème** : le code teste `any(p["first_alert"] is not None ...)` — « au moins une venue » — pas « exactement une ». Reproduit sur un corpus synthétique (Bitstamp **et** Binance à 0.985 pendant 3 h, agrégateur à 0.999) : `H1 = SUPPORTED`, et le champ `computed.venue_deviations_above_threshold` liste **les deux** venues. La ligne de rationale produite par `engine._hypothesis_line` dit alors « H1 … A single venue deviated while the aggregate stayed pegged » : le dossier affirme une chose et son propre tableau en affirme une autre. (Effet secondaire bénin : dans ce cas H2 reste INCONCLUSIVE, donc la règle 2 ne peut pas s'armer sur cette erreur.)

**Correctif** (une ligne) :
```python
alerting = [p for p in venue_profile.values() if p["first_alert"] is not None]
single_venue_alert = len(alerting) == 1
```

**Si on ne le fait pas** : la thèse « dislocation locale à une seule venue » — l'argument central du cas USDC — est imprimée dans le dossier même quand deux exchanges indépendants décrochent.

### 5. Le chiffre de couverture publié compte l'agrégateur comme venue indépendante
`src/orvyren/quality/checks.py:L50` vs `src/orvyren/decision/scenarios.py:L68` et `:531-532`

**Ce que c'est** : le résumé du pipeline affiche « 145 h with >= 2 independent price venues » (`run_pipeline.py` → `quality_report.json`).

**Problème** : `checks.INDEPENDENT_PRICE_VENUES = ("defillama", "binance", "bitstamp")` inclut DeFiLlama, alors que le module de décision dit explicitement l'inverse deux fois (« Independent venues are the two exchanges … DeFiLlama is the aggregator and is **never** counted as an independent venue »). La même règle porte donc deux définitions. Mesuré sur le corpus livré : 145 h selon le gate, **83 h** si l'on ne compte que Binance+Bitstamp (62 h n'ont que l'agrégateur + un exchange). Le chiffre mis en avant dans la synthèse et dans `quality_report.json` est gonflé de 75 %.

**Correctif** : `INDEPENDENT_PRICE_VENUES = ("binance", "bitstamp")` et exposer séparément une couverture « agrégateur inclus » si elle est utile.

**Si on ne le fait pas** : un chiffre de qualité de données faux est cité comme preuve de rigueur, alors que c'est précisément la définition qui décide si H1/H2 sont évaluables.

---

## À corriger ensuite

### 6. Un montant à plus de 6 décimales est autorisé par la politique puis fait planter la conversion
`src/orvyren/policy/__init__.py:L122-130`, `src/orvyren/execution/verify.py:L39-50`, `run_execution_demo.py:L58-59`

**Ce que c'est** : R4 valide `0 < amount <= 100` sur un `float` ; la conversion en unités de base exige un entier de micro-USDC.

**Problème** : `amount = 1.0000001` → `PolicyDecision("ALLOW")`, puis `value_to_base_units` lève `ValueError: amount 1.0000001 has more than 6 decimals`. Dans `build_instruction`, cette exception n'est pas rattrapée : la démo meurt avec une trace au lieu de refuser proprement. Un montant issu d'une somme de floats (`0.1+0.2`) ou d'un JSON (`33.3333333`) suffit.

**Correctif** : refuser dans la politique plutôt que plus loin :
```python
elif intent.amount != round(intent.amount, 6):
    fail("R4-amount", "AMOUNT_PRECISION")
```
(et garder le `ValueError` de `value_to_base_units` comme filet).

**Si on ne le fait pas** : la couche qui doit refuser laisse passer, et le refus se transforme en crash au moment d'écrire une instruction.

### 7. Une série d'offre à zéro fait planter la classification (`ZeroDivisionError`)
`src/orvyren/decision/scenarios.py:L509-523` (`_supply_changes`), appelé en `:575`

**Ce que c'est** : H2 mesure la variation d'offre en circulation sur 24 h.

**Problème** : `(current.value - previous.value) / previous.value` sans garde. Vérifié : un corpus dont une ligne `circulating_usd` vaut `0.0` lève `ZeroDivisionError` — alors que `integrity_flags` sait signaler `non_positive_value` et que le module promet « a loud failure over silently reasoning on bad data ». Ici ce n'est pas un refus, c'est un crash au milieu de la décision.

**Correctif** :
```python
if previous.value <= 0:
    continue        # ou marquer la paire non calculable -> missing_inputs
```

**Si on ne le fait pas** : un corpus dégradé (source qui renvoie 0 un jour) arrête tout le pipeline au lieu de rendre `INCONCLUSIVE`.

### 8. Deux SHA-256 différents pour le même dossier, sous des noms qui se ressemblent
`src/orvyren/audit/dossier.py:L809-830`, `src/orvyren/ui/server.py:L80-81`, `run_audit.py:L123`

**Ce que c'est** : le dossier embarque un « self-hash » (SHA-256 du fichier avec son propre champ remis à 64 zéros) et l'outil d'audit affiche `sha256 (md)`.

**Problème** : `build()` renvoie **deux** valeurs pour le même fichier — `sha256` (self-hash) et `sha256_md_file` (digest des octets) — mesurées différentes (`fb31f2c8…` vs `e1010d9f…`). `run_audit.py` imprime la première, `/api/dossier` sert la seconde sous le nom `sha256_md`. Un tiers qui compare le nombre affiché par la CLI avec celui du serveur conclut, à tort, que le dossier a été modifié.

**Correctif** : nommer les deux explicitement partout (`self_hash` / `file_sha256`) et n'en publier qu'un comme « digest à comparer », l'autre en note de méthode.

**Si on ne le fait pas** : la vérification « je recalcule le hash et je compare » — argument central du dossier — produit un faux positif d'altération.

### 9. Aucun test ne fait échouer les constats 1, 2 et 3
`tests/test_demo_kit.py:L671-677`, `tests/test_policy.py:L88`

**Ce que c'est** : les trois risques ci-dessus portent sur l'argent et l'autorisation.

**Problème** : le seul test multi-logs fige le comportement actuel (transfert d'un tiers `C → C`, pas un débit du payeur) ; le cumul n'est testé qu'en unitaire avec une valeur injectée (`cumulative_spent=280.0`), jamais via le preflight ; R6 n'est jamais testé avec une échéance passée dans le chemin de démo. Ces trois tests casseraient si les correctifs 1–3 étaient appliqués — c'est exactement le signe qu'ils manquent.

**Correctif** : trois tests, un par constat, qui échouent aujourd'hui (`assertFalse(verify(...)["ok"])`, `DENY/AMOUNT_ABOVE_PERIOD_CAP` sur un 4ᵉ run, `PERMISSION_EXPIRED` sur une horloge réelle).

**Si on ne le fait pas** : les correctifs seront défaits au premier remaniement, sans bruit.

---

## Bonus

### 10. Deux décodeurs de `Transfer` qui doivent changer ensemble
`src/orvyren/execution/verify.py:L63-111` et `scripts/demo/verify_receipt.py:L71-86`

**Ce que c'est** : `verify.py` décode et choisit le meilleur log ; `verify_full` redécode les mêmes logs avec `exact_transfer_matches`.

**Problème** : la même règle (quels logs compter, quel log retenir) est écrite deux fois et a divergé (constat 1 : `max()` d'un côté, `exact_matches == 1` de l'autre). Toute correction doit être faite deux fois.

**Correctif** : `verify.py` expose une seule fonction `matching_transfers(receipt, token, sender, recipient, amount)` qui rend `(tous, exacts)` ; `verify_full` l'appelle et n'ajoute que les contrôles d'enveloppe (`receipt.to`, module, reorg). ≈ −60 lignes.

**Si on ne le fait pas** : les deux vérificateurs continueront de diverger silencieusement, et le kit (celui qui produit les preuves) n'est pas celui qu'on relit.

### 11. `sha256_file` recopié quatre fois, `normalize_address` deux fois
`make_package.py:L54`, `run_pipeline.py:L48`, `src/orvyren/audit/dossier.py:L126`, `src/orvyren/evaluation/windows.py:L299` ; `scripts/demo/common.py:L357` vs `src/orvyren/execution/chain.py:L113`

**Ce que c'est** : le digest de fichier normalise les CRLF avant de hasher (règle nécessaire pour être indépendant de la plateforme).

**Problème** : quatre copies de la même règle ; trois le font, et une divergence sur cette normalisation casse la comparaison de hashes entre artefacts et rapports — c'est le genre d'écart qui ne se voit qu'au moment où on en a besoin.

**Correctif** : une seule implémentation (`orvyren.audit.dossier.sha256_file`) importée par les trois scripts ; idem pour `normalize_address` (garder celle de `execution/chain.py`, `common` l'importe déjà indirectement). ≈ −40 lignes.

**Si on ne le fait pas** : cinq endroits à corriger le jour où la règle de normalisation change (fins de ligne, encodage).

### 12. Branche morte dans `integrity_flags`
`src/orvyren/decision/scenarios.py:L286-295`

**Ce que c'est** : H3 soutient « artefact de données » sur trois drapeaux, dont `timestamp_not_utc`.

**Problème** : `load_observations` (`:159-164`) refuse un timestamp naïf puis convertit en UTC ; `observation.ts.utcoffset()` vaut donc toujours 0. Le drapeau ne peut jamais se déclencher, et il est compté dans `structural_flag_count`. Vérifié : aucun des 520 enregistrements du corpus ne peut le produire.

**Correctif** : supprimer le bloc, ou tester l'offset sur `timestamp_utc` brut (la chaîne d'origine) si l'intention était de contrôler la source.

**Si on ne le fait pas** : un critère annoncé dans le dossier n'a aucun code derrière lui. ≈ −10 lignes.

### 13. `Journal.append` relit tout le fichier deux fois par écriture
`scripts/demo/common.py:L728-749` (`self.count()` puis `self.head_hash(stream)`)

**Ce que c'est** : chaque enregistrement du journal chaîné calcule son `prev_hash`.

**Problème** : deux lectures complètes du JSONL par ajout, soit O(n²) sur une session ; à 300 enregistrements c'est invisible, à 10 000 ça ne l'est plus. Non bloquant à la charge supposée — signalé comme dette, pas comme incident.

**Correctif** : garder `count` et le head par flux en mémoire dans l'instance (ils sont déjà reconstructibles par `verify()`).

**Si on ne le fait pas** : rien à l'échelle démo ; le jour où le journal sert de source à un rejeu long, l'écriture devient le coût dominant.

### 14. `ArchiveRpc.call` confond « résultat null » et « aucune réponse »
`src/orvyren/data/rpc.py:L344-347`

**Ce que c'est** : le client d'archive essaie chaque endpoint jusqu'à obtenir un `result` non nul.

**Problème** : `if body.get("result") is not None` — une méthode qui répond légitimement `null` (par exemple `eth_getTransactionReceipt` pour un hash inconnu, exactement ce que fait `execution/chain.py:L159-162`) est traitée comme un échec : tous les endpoints sont retentés puis `RpcError("no endpoint answered")`. Aucun appelant actuel de `ArchiveRpc` n'utilise une telle méthode, donc c'est latent, pas actif ; la distinction `"result" in body` suffit.

**Correctif** :
```python
if isinstance(body, dict) and "result" in body:
    ...            # null est une réponse valide
```

**Si on ne le fait pas** : le premier appelant qui interroge un reçu ou un bloc absent reçoit « aucun endpoint n'a répondu » et cherche une panne réseau inexistante.

---

## Verdict :

Le cœur financier est mieux tenu que la moyenne du genre (politique sans LLM, montants convertis en `Decimal`, deux vérificateurs, journal chaîné, 423 tests verts), mais quatre défauts portent sur l'argent et l'autorisation : un reçu avec un débit supplémentaire du payeur est déclaré conforme, le plafond cumulé n'est jamais alimenté, l'échéance de permission ne peut pas refuser, et le chiffre de couverture publié compte l'agrégateur comme preuve indépendante. À corriger avant toute démonstration jugée sur l'auditabilité : **1, 2, 3, 5** (le 4 est le plus visible dans le dossier). Rien à faire sur l'échelle : à un processus, c'est cohérent.

Lean : -110 lignes environ (constats 10, 11, 12, et le `max()`/`exact_matches` fusionné), 0 dépendance en moins (`eth-account` reste isolé au signataire, `matplotlib` reste non déclaré — déjà R10).

Non vérifié : `scripts/demo/setup_chain.py` (79 k), `scripts/demo/demo.py` au-delà des runs A/B (71 k), `scripts/demo/build_audit_packet.py`, `scripts/demo/calls.py`, l'essentiel de `scripts/demo/preflight.py` (P6–P12 et D1–D10 lus en titres seulement), `scripts/reconstruct_*.py`, `scripts/freeze_sprint0.py`, `collect_corpus.py` (seul `--offline` a été regardé), les DOC 1–4 (>500 k de documentation) et `docs/RISKS_XANA.md` en diagonale (titres + R2/R3/R5/R6) ; les répertoires de données `corpus/`, `fixtures/`, `frozen/`, `evidence/` n'ont pas été lus ligne à ligne (seuls les agrégats nécessaires aux constats 3, 5 et 7 ont été recalculés). Concurrence multi-processus non testée (hors charge supposée).
