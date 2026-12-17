// SPDX-License-Identifier: LicenseRef-BUSL
pragma solidity ^0.8.0;

import {Script} from 'forge-std/Script.sol';
import {console2 as console} from 'forge-std/console2.sol';
import {IHub} from 'src/hub/interfaces/IHub.sol';
import {IHubConfigurator} from 'src/hub/interfaces/IHubConfigurator.sol';
import {ISpoke} from 'src/spoke/interfaces/ISpoke.sol';
import {ISpokeConfigurator} from 'src/spoke/interfaces/ISpokeConfigurator.sol';
import {IAaveOracle} from 'src/spoke/interfaces/IAaveOracle.sol';
import {IAssetInterestRateStrategy} from 'src/hub/interfaces/IAssetInterestRateStrategy.sol';
import {AaveV4TokenizationSpokeBatch} from 'src/deployments/batches/AaveV4TokenizationSpokeBatch.sol';
import {TestnetERC20} from 'tests/helpers/mocks/TestnetERC20.sol';
import {MockPriceFeed} from 'tests/helpers/mocks/MockPriceFeed.sol';

/// @title AaveV4BenchOps
/// @notice Test-environment scenario for the cross-chain gas benchmark (local Casper EVM vs anvil), run after
/// AaveV4DeployBench. Lists two assets on the core hub and main spoke with the parameters Aave's own test setup
/// uses (tests/setup/Base.t.sol, BaseState.sol), runs a user lifecycle (supply, collateral, borrow, repay,
/// withdraw, liquidation) from separate accounts, then deploys the 37 tokenization spokes of the mainnet
/// main market (one AaveV4TokenizationSpokeBatch each) to complete the 139-contract deployment set.
/// Addresses come from the deployment report via env; private keys via env (never argv).
contract AaveV4BenchOps is Script {
  address hub;
  address spoke;
  uint256 adminPk;
  uint256 alicePk;
  uint256 bobPk;
  uint256 liqPk;
  TestnetERC20 weth;
  TestnetERC20 usdc;
  MockPriceFeed wethFeed;
  uint256 oracleUnit;
  uint256 wethReserve;
  uint256 usdcReserve;

  function run() external {
    hub = vm.envAddress('HUB');
    spoke = vm.envAddress('SPOKE');
    adminPk = vm.envUint('ADMIN_PK');
    alicePk = vm.envUint('ALICE_PK');
    bobPk = vm.envUint('BOB_PK');
    liqPk = vm.envUint('LIQUIDATOR_PK');

    _list();
    _bob();
    _alice();
    _liquidate();
    _tokenizationSpokes();
    console.log('reserves', wethReserve, usdcReserve);
  }

  /// @dev Admin: test tokens, mock price feeds, list both assets on the core hub and the main spoke.
  function _list() internal {
    vm.startBroadcast(adminPk);
    weth = new TestnetERC20('Bench Wrapped Ether', 'bWETH', 18);
    usdc = new TestnetERC20('Bench USD Coin', 'bUSDC', 6);
    uint8 dec = IAaveOracle(ISpoke(spoke).ORACLE()).decimals();
    oracleUnit = 10 ** dec;
    wethFeed = new MockPriceFeed(dec, 'bWETH/USD', 2000 * oracleUnit);
    MockPriceFeed usdcFeed = new MockPriceFeed(dec, 'bUSDC/USD', oracleUnit);
    uint256 wethAsset = _addAsset(address(weth));
    uint256 usdcAsset = _addAsset(address(usdc));
    wethReserve = _addReserve(wethAsset, address(wethFeed), 80_00, 105_00);
    usdcReserve = _addReserve(usdcAsset, address(usdcFeed), 78_00, 102_00);
    weth.mint(vm.addr(alicePk), 100e18);
    usdc.mint(vm.addr(bobPk), 1_000_000e6);
    usdc.mint(vm.addr(liqPk), 100_000e6);
    vm.stopBroadcast();
  }

  function _addAsset(address underlying) internal returns (uint256 assetId) {
    bytes memory irData = abi.encode(
      IAssetInterestRateStrategy.InterestRateData({
        optimalUsageRatio: 90_00,
        baseDrawnRate: 5_00,
        rateGrowthBeforeOptimal: 5_00,
        rateGrowthAfterOptimal: 5_00
      })
    );
    address hubConfigurator = vm.envAddress('HUB_CONFIGURATOR');
    assetId = IHubConfigurator(hubConfigurator).addAsset(
      hub, underlying, vm.envAddress('TREASURY_SPOKE'), 10_00, vm.envAddress('IR_STRATEGY'), irData
    );
    IHubConfigurator(hubConfigurator).addSpoke(
      hub,
      spoke,
      assetId,
      IHub.SpokeConfig({
        addCap: type(uint40).max,
        drawCap: type(uint40).max,
        riskPremiumThreshold: 1000_00,
        active: true,
        halted: false
      })
    );
  }

  function _addReserve(
    uint256 assetId,
    address feed,
    uint16 collateralFactor,
    uint32 maxBonus
  ) internal returns (uint256) {
    return
      ISpokeConfigurator(vm.envAddress('SPOKE_CONFIGURATOR')).addReserve(
        spoke,
        hub,
        assetId,
        feed,
        ISpoke.ReserveConfig({
          collateralRisk: 15_00,
          paused: false,
          frozen: false,
          borrowable: true,
          receiveSharesEnabled: true
        }),
        ISpoke.DynamicReserveConfig({
          collateralFactor: collateralFactor,
          maxLiquidationBonus: maxBonus,
          liquidationFee: 10_00
        })
      );
  }

  /// @dev Bob: liquidity provider.
  function _bob() internal {
    address bob = vm.addr(bobPk);
    vm.startBroadcast(bobPk);
    usdc.approve(spoke, type(uint256).max);
    ISpoke(spoke).supply(usdcReserve, 500_000e6, bob);
    ISpoke(spoke).supply(usdcReserve, 250_000e6, bob);
    vm.stopBroadcast();
  }

  /// @dev Alice: borrower lifecycle.
  function _alice() internal {
    address alice = vm.addr(alicePk);
    vm.startBroadcast(alicePk);
    weth.approve(spoke, type(uint256).max);
    ISpoke(spoke).supply(wethReserve, 10e18, alice);
    ISpoke(spoke).setUsingAsCollateral(wethReserve, true, alice);
    ISpoke(spoke).borrow(usdcReserve, 12_000e6, alice);
    ISpoke(spoke).borrow(usdcReserve, 1_000e6, alice);
    usdc.approve(spoke, type(uint256).max);
    ISpoke(spoke).repay(usdcReserve, 500e6, alice);
    ISpoke(spoke).supply(wethReserve, 1e18, alice);
    ISpoke(spoke).withdraw(wethReserve, 0.5e18, alice);
    vm.stopBroadcast();
  }

  /// @dev Market move (bWETH 2000 -> 1400 puts alice below health factor 1), liquidation, LP exit.
  function _liquidate() internal {
    vm.startBroadcast(adminPk);
    wethFeed.setPrice(1400 * oracleUnit);
    vm.stopBroadcast();

    vm.startBroadcast(liqPk);
    usdc.approve(spoke, type(uint256).max);
    ISpoke(spoke).liquidationCall(wethReserve, usdcReserve, vm.addr(alicePk), 4_000e6, false);
    vm.stopBroadcast();

    vm.startBroadcast(bobPk);
    ISpoke(spoke).withdraw(usdcReserve, 100_000e6, vm.addr(bobPk));
    vm.stopBroadcast();
  }

  /// @dev Admin: the 37 tokenization spokes of the mainnet main market.
  function _tokenizationSpokes() internal {
    vm.startBroadcast(adminPk);
    for (uint256 i = 0; i < 37; ++i) {
      new AaveV4TokenizationSpokeBatch({
        hub_: hub,
        underlying_: i % 2 == 0 ? address(weth) : address(usdc),
        proxyAdminOwner_: vm.addr(adminPk),
        shareName_: string.concat('Bench Tokenized ', vm.toString(i)),
        shareSymbol_: string.concat('btk', vm.toString(i)),
        salt_: keccak256(abi.encode('casper-aave-bench-tok', i))
      });
    }
    vm.stopBroadcast();
  }
}
