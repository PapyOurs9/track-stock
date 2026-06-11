-- ============================================================
-- MarketAgent V1 -- Watchlist Seed Data
-- Classification stockée dans la colonne [sector]
-- ============================================================

USE MarketAgent;
GO

-- Supprime les entrées de démo insérées dans schema.sql si elles existent
DELETE FROM Watchlist WHERE ticker IN (
    'AAPL','MSFT','NVDA','AMZN','GOOGL','META','JPM','XOM',
    'SPY','QQQ','GLD','TLT','BTC-USD','ETH-USD','SOL-USD'
);
GO

-- ============================================================
-- STOCKS — CORE LONG TERM
-- Grandes entreprises à fort moat, position dominante mondiale
-- ============================================================
INSERT INTO Watchlist (ticker, name, asset_type, exchange, sector, currency, notes) VALUES
('ASML',  'ASML Holding N.V.',               'STOCK', 'NASDAQ', 'CORE_LONG_TERM', 'USD', 'Monopole mondial lithographie EUV — indispensable à toute la chaîne semi-conducteurs'),
('TSM',   'Taiwan Semiconductor Manufacturing','STOCK','NYSE',  'CORE_LONG_TERM', 'USD', 'Foundry n°1 mondial, fabrique les puces NVDA/AAPL/AMD'),
('NVDA',  'NVIDIA Corporation',               'STOCK', 'NASDAQ', 'CORE_LONG_TERM', 'USD', 'Leader GPU/IA, infrastructure computing de l''ère AI'),
('AMZN',  'Amazon.com Inc.',                  'STOCK', 'NASDAQ', 'CORE_LONG_TERM', 'USD', 'AWS + e-commerce + ads, cash machine multi-décennie'),
('AVGO',  'Broadcom Inc.',                    'STOCK', 'NASDAQ', 'CORE_LONG_TERM', 'USD', 'Semi-conducteurs réseaux + software infra, dividendes croissants'),
('ANET',  'Arista Networks Inc.',             'STOCK', 'NYSE',   'CORE_LONG_TERM', 'USD', 'Réseaux datacenter hyperscalers, croissance organique solide');

-- ============================================================
-- STOCKS — GROWTH
-- Croissance forte, valorisation élevée mais marché en expansion
-- ============================================================
INSERT INTO Watchlist (ticker, name, asset_type, exchange, sector, currency, notes) VALUES
('PLTR',  'Palantir Technologies Inc.',       'STOCK', 'NYSE',   'GROWTH', 'USD', 'Plateforme IA gouvernements + entreprises, AIP en forte traction'),
('NOW',   'ServiceNow Inc.',                  'STOCK', 'NYSE',   'GROWTH', 'USD', 'Automatisation IT enterprise, RPO record, génère du FCF'),
('AMD',   'Advanced Micro Devices Inc.',      'STOCK', 'NASDAQ', 'GROWTH', 'USD', 'CPUs + GPUs datacenter, challenger sérieux de NVDA sur MI300'),
('MRVL',  'Marvell Technology Inc.',          'STOCK', 'NASDAQ', 'GROWTH', 'USD', 'Custom silicon IA + réseaux optiques datacenter, contrats hyperscalers'),
('AIQUY', 'Airbus SE (ADR)',                  'STOCK', 'OTC',    'GROWTH', 'USD', 'Aérospatiale civile + défense européenne, carnet de commandes record'),
('SAFRY', 'Safran SA (ADR)',                  'STOCK', 'OTC',    'GROWTH', 'USD', 'Moteurs LEAP + équipements avionique, aftermarket récurrent');

-- ============================================================
-- STOCKS — SPECULATIVE
-- Haut potentiel, haut risque, horizon 2-5 ans minimum
-- ============================================================
INSERT INTO Watchlist (ticker, name, asset_type, exchange, sector, currency, notes) VALUES
('RGTI',  'Rigetti Computing Inc.',           'STOCK', 'NASDAQ', 'SPECULATIVE', 'USD', 'Ordinateur quantique cloud — commercial mais non rentable'),
('IONQ',  'IonQ Inc.',                        'STOCK', 'NYSE',   'SPECULATIVE', 'USD', 'Quantum computing ions piégés, partenariats AWS/Azure/Google'),
('SOUN',  'SoundHound AI Inc.',               'STOCK', 'NASDAQ', 'SPECULATIVE', 'USD', 'IA vocale embarquée automobile + restauration, croissance 80%+/an'),
('SATL',  'Satellogic Inc.',                  'STOCK', 'NASDAQ', 'SPECULATIVE', 'USD', 'Imagerie satellite sub-mètre, contrats gouvernements'),
('ONDS',  'Ondas Holdings Inc.',              'STOCK', 'NASDAQ', 'SPECULATIVE', 'USD', 'Réseaux industriels privés + drones ferroviaires'),
('ACHR',  'Archer Aviation Inc.',             'STOCK', 'NYSE',   'SPECULATIVE', 'USD', 'eVTOL air taxi, accord United Airlines, certification FAA en cours'),
('ABAT',  'American Battery Technology Co.', 'STOCK', 'NASDAQ', 'SPECULATIVE', 'USD', 'Recyclage batteries lithium + extraction Nevada'),
('IBRX',  'ImmunityBio Inc.',                'STOCK', 'NASDAQ', 'SPECULATIVE', 'USD', 'Immunothérapie cancers — anktiva approuvé FDA 2024');

-- ============================================================
-- STOCKS — DEFENSE
-- Secteur défense, contrats gouvernementaux longs termes
-- ============================================================
INSERT INTO Watchlist (ticker, name, asset_type, exchange, sector, currency, notes) VALUES
('LMT',   'Lockheed Martin Corporation',      'STOCK', 'NYSE',   'DEFENSE', 'USD', 'F-35, missiles, spatial — dividende croissant depuis 20 ans'),
('NOC',   'Northrop Grumman Corporation',     'STOCK', 'NYSE',   'DEFENSE', 'USD', 'B-21 Raider, missiles balistiques, cyber, dividende solide');

-- ============================================================
-- STOCKS — ENERGY
-- Énergie conventionnelle + nucléaire
-- ============================================================
INSERT INTO Watchlist (ticker, name, asset_type, exchange, sector, currency, notes) VALUES
('HAL',   'Halliburton Company',              'STOCK', 'NYSE',   'ENERGY', 'USD', 'Services pétroliers n°2 mondial, leverage sur prix pétrole'),
('SLB',   'SLB (Schlumberger)',               'STOCK', 'NYSE',   'ENERGY', 'USD', 'Services pétroliers n°1 mondial, forte exposition international'),
('CCJ',   'Cameco Corporation',               'STOCK', 'NYSE',   'ENERGY', 'USD', 'Producteur uranium n°1 Occident, demande nucléaire en hausse');

-- ============================================================
-- ETF
-- ============================================================
INSERT INTO Watchlist (ticker, name, asset_type, exchange, sector, currency, notes) VALUES
('PAEEM', 'Amundi PEA S&P 500 ESG UCITS ETF Acc', 'ETF', 'EURONEXT', 'ETF', 'EUR', 'ETF S&P 500 éligible PEA (France) — réplication synthétique ESG');

-- ============================================================
-- CRYPTO
-- ============================================================
INSERT INTO Watchlist (ticker, name, asset_type, exchange, sector, currency, notes) VALUES
('BTC-USD', 'Bitcoin',  'CRYPTO', NULL, 'CRYPTO', 'USD', 'Store of value, cycle halving, dominance macro crypto'),
('ETH-USD', 'Ethereum', 'CRYPTO', NULL, 'CRYPTO', 'USD', 'Smart contracts, DeFi, ETFs spot approuvés 2024'),
('SOL-USD', 'Solana',   'CRYPTO', NULL, 'CRYPTO', 'USD', 'L1 haute performance, DePIN + memecoins, forte activité on-chain');
GO

-- ============================================================
-- VERIFICATION
-- ============================================================
SELECT
    sector          AS classification,
    asset_type,
    COUNT(*)        AS nb_assets,
    STRING_AGG(ticker, ', ') WITHIN GROUP (ORDER BY ticker) AS tickers
FROM Watchlist
GROUP BY sector, asset_type
ORDER BY asset_type, sector;
GO
