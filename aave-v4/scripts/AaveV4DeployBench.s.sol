// SPDX-License-Identifier: LicenseRef-BUSL
pragma solidity ^0.8.0;

import {AaveV4DeployBatchBaseScript} from 'scripts/deploy/AaveV4DeployBatchBase.s.sol';
import {InputUtils} from 'src/deployments/utils/libraries/InputUtils.sol';

/// @title AaveV4DeployBench
/// @notice Test-environment copy of AaveV4DeployAnvil for a cross-chain gas benchmark (local Casper EVM vs anvil).
/// Mirrors the Ethereum mainnet main-market topology: 4 hubs and 14 spokes. Identical inputs on every chain;
/// the only change from the anvil example is that the expected chain id is the connected chain's id and the
/// native wrapper address comes from the environment.
contract AaveV4DeployBench is AaveV4DeployBatchBaseScript {
  address public weth;

  /// @dev WETH9 is deployed beforehand as its own transaction (BENCH_WETH), identically on every chain.
  constructor() AaveV4DeployBatchBaseScript('bench-deploy') {
    weth = vm.envAddress('BENCH_WETH');
  }

  function _getDeployInputs() internal view override returns (InputUtils.FullDeployInputs memory inputs) {
    string[] memory hubLabels = new string[](4);
    hubLabels[0] = 'core';
    hubLabels[1] = 'plus';
    hubLabels[2] = 'prime';
    hubLabels[3] = 'global-dollar';

    string[] memory spokeLabels = new string[](14);
    spokeLabels[0] = 'bluechip';
    spokeLabels[1] = 'ethena-correlated';
    spokeLabels[2] = 'ethena-ecosystem';
    spokeLabels[3] = 'forex';
    spokeLabels[4] = 'gold';
    spokeLabels[5] = 'lombard-btc';
    spokeLabels[6] = 'main';
    spokeLabels[7] = 'paxg-gold';
    spokeLabels[8] = 'usdg-pendle';
    spokeLabels[9] = 'etherfi';
    spokeLabels[10] = 'kelp';
    spokeLabels[11] = 'lido';
    spokeLabels[12] = 'paxg-paxos';
    spokeLabels[13] = 'usdg-maple';

    inputs = InputUtils.FullDeployInputs({
      accessManagerAdmin: address(0),
      proxyAdminOwner: address(0),
      hubAdmin: address(0),
      hubConfiguratorAdmin: address(0),
      treasurySpokeOwner: address(0),
      spokeAdmin: address(0),
      spokeConfiguratorAdmin: address(0),
      gatewayOwner: address(0),
      positionManagerOwner: address(0),
      nativeWrapper: weth,
      deployNativeTokenGateway: true,
      deploySignatureGateway: true,
      deployPositionManagers: true,
      grantRoles: true,
      hubLabels: hubLabels,
      spokeLabels: spokeLabels,
      spokeMaxReservesLimits: new uint16[](0),
      salt: keccak256('casper-aave-bench')
    });
  }

  function _expectedChainId() internal view override returns (uint256) {
    return block.chainid;
  }

  function _executeUserPrompt() internal override {}
}
