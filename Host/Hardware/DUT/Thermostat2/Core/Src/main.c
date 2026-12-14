/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.c
  * @brief          : Main program body
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"
#include "cmsis_os.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include "FreeRTOS.h"
#include "queue.h"
#include "task.h"

/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */
typedef struct
{
  uint32_t epoch;
  uint8_t byte;
} UartRxItem;

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */
#define LOOP_HEADER 0x02U
#define DEMO_HEADER 0x01U
#define UART_RX_QUEUE_DEPTH 64U
#define UART_RX_RETRY_TICKS pdMS_TO_TICKS(20U)

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/

/* USER CODE BEGIN PM */
#define SIGNAL_HIGH(name) (name##_GPIO_Port->BSRR = (uint32_t)name##_Pin)
#define SIGNAL_LOW(name)  (name##_GPIO_Port->BSRR = ((uint32_t)name##_Pin << 16U))

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

UART_HandleTypeDef huart1;
UART_HandleTypeDef huart2;

/* Definitions for defaultTask */
osThreadId_t defaultTaskHandle;
const osThreadAttr_t defaultTask_attributes = {
  .name = "defaultTask",
  .stack_size = 512 * 4,
  .priority = (osPriority_t) osPriorityNormal,
};
/* Definitions for ledTask */
osThreadId_t ledTaskHandle;
const osThreadAttr_t ledTask_attributes = {
  .name = "ledTask",
  .stack_size = 128 * 4,
  .priority = (osPriority_t) osPriorityLow,
};
/* USER CODE BEGIN PV */
static QueueHandle_t uartRxQueue;
static uint8_t rx_byte;
/* ISR owns epoch changes; task reads the aligned 32-bit value. */
static volatile uint32_t rx_epoch;
static volatile uint8_t rx_rearm_needed;
/* Independent fault sources; valid UART traffic must not clear overtemperature. */
static volatile uint8_t transport_fault;
static volatile uint8_t thermostat_fault;

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_USART1_UART_Init(void);
static void MX_USART2_UART_Init(void);
void StartDefaultTask(void *argument);
void StartTask02(void *argument);

/* USER CODE BEGIN PFP */

/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */

/* USER CODE END 0 */

/**
  * @brief  The application entry point.
  * @retval int
  */
int main(void)
{

  /* USER CODE BEGIN 1 */

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */

  /* USER CODE END Init */

  /* Configure the system clock */
  SystemClock_Config();

  /* USER CODE BEGIN SysInit */

  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_USART1_UART_Init();
  MX_USART2_UART_Init();
  /* USER CODE BEGIN 2 */

  /* USER CODE END 2 */

  /* Init scheduler */
  osKernelInitialize();

  /* USER CODE BEGIN RTOS_MUTEX */
  /* add mutexes, ... */
  /* USER CODE END RTOS_MUTEX */

  /* USER CODE BEGIN RTOS_SEMAPHORES */
  /* add semaphores, ... */
  /* USER CODE END RTOS_SEMAPHORES */

  /* USER CODE BEGIN RTOS_TIMERS */
  /* start timers, add new ones, ... */
  /* USER CODE END RTOS_TIMERS */

  /* USER CODE BEGIN RTOS_QUEUES */
  uartRxQueue = xQueueCreate(UART_RX_QUEUE_DEPTH, sizeof(UartRxItem));
  if (uartRxQueue == NULL)
  {
    SIGNAL_HIGH(DUT_FAULT);
    Error_Handler();
  }

/* USER CODE END RTOS_QUEUES */

  /* Create the thread(s) */
  /* creation of defaultTask */
  defaultTaskHandle = osThreadNew(StartDefaultTask, NULL, &defaultTask_attributes);

  /* creation of ledTask */
  ledTaskHandle = osThreadNew(StartTask02, NULL, &ledTask_attributes);

  /* USER CODE BEGIN RTOS_THREADS */
  if (defaultTaskHandle == NULL || ledTaskHandle == NULL)
  {
    Error_Handler();
  }
  /* add threads, ... */
  /* USER CODE END RTOS_THREADS */

  /* USER CODE BEGIN RTOS_EVENTS */
  /* add events, ... */
  /* USER CODE END RTOS_EVENTS */

  /* Initialize leds */
  BSP_LED_Init(LED2);

  /* Initialize USER push-button, will be used to trigger an interrupt each time it's pressed.*/
  BSP_PB_Init(BUTTON_USER, BUTTON_MODE_EXTI);

  /* Start scheduler */
  osKernelStart();

  /* We should never get here as control is now taken by the scheduler */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {

    
    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */
  }
  /* USER CODE END 3 */
}

/**
  * @brief System Clock Configuration
  * @retval None
  */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  /** Configure the main internal regulator output voltage
  */
  __HAL_RCC_PWR_CLK_ENABLE();
  __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE3);

  /** Initializes the RCC Oscillators according to the specified parameters
  * in the RCC_OscInitTypeDef structure.
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSI;
  RCC_OscInitStruct.HSIState = RCC_HSI_ON;
  RCC_OscInitStruct.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSI;
  RCC_OscInitStruct.PLL.PLLM = 16;
  RCC_OscInitStruct.PLL.PLLN = 336;
  RCC_OscInitStruct.PLL.PLLP = RCC_PLLP_DIV4;
  RCC_OscInitStruct.PLL.PLLQ = 2;
  RCC_OscInitStruct.PLL.PLLR = 2;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }

  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK|RCC_CLOCKTYPE_SYSCLK
                              |RCC_CLOCKTYPE_PCLK1|RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV2;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV1;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_2) != HAL_OK)
  {
    Error_Handler();
  }
}

/**
  * @brief USART1 Initialization Function
  * @param None
  * @retval None
  */
static void MX_USART1_UART_Init(void)
{

  /* USER CODE BEGIN USART1_Init 0 */

  /* USER CODE END USART1_Init 0 */

  /* USER CODE BEGIN USART1_Init 1 */

  /* USER CODE END USART1_Init 1 */
  huart1.Instance = USART1;
  huart1.Init.BaudRate = 115200;
  huart1.Init.WordLength = UART_WORDLENGTH_8B;
  huart1.Init.StopBits = UART_STOPBITS_1;
  huart1.Init.Parity = UART_PARITY_NONE;
  huart1.Init.Mode = UART_MODE_TX_RX;
  huart1.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  huart1.Init.OverSampling = UART_OVERSAMPLING_16;
  if (HAL_UART_Init(&huart1) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN USART1_Init 2 */

  /* USER CODE END USART1_Init 2 */

}

/**
  * @brief USART2 Initialization Function
  * @param None
  * @retval None
  */
static void MX_USART2_UART_Init(void)
{

  /* USER CODE BEGIN USART2_Init 0 */

  /* USER CODE END USART2_Init 0 */

  /* USER CODE BEGIN USART2_Init 1 */

  /* USER CODE END USART2_Init 1 */
  huart2.Instance = USART2;
  huart2.Init.BaudRate = 115200;
  huart2.Init.WordLength = UART_WORDLENGTH_8B;
  huart2.Init.StopBits = UART_STOPBITS_1;
  huart2.Init.Parity = UART_PARITY_NONE;
  huart2.Init.Mode = UART_MODE_TX_RX;
  huart2.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  huart2.Init.OverSampling = UART_OVERSAMPLING_16;
  if (HAL_UART_Init(&huart2) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN USART2_Init 2 */

  /* USER CODE END USART2_Init 2 */

}

/**
  * @brief GPIO Initialization Function
  * @param None
  * @retval None
  */
static void MX_GPIO_Init(void)
{
  GPIO_InitTypeDef GPIO_InitStruct = {0};
  /* USER CODE BEGIN MX_GPIO_Init_1 */

  /* USER CODE END MX_GPIO_Init_1 */

  /* GPIO Ports Clock Enable */
  __HAL_RCC_GPIOC_CLK_ENABLE();
  __HAL_RCC_GPIOH_CLK_ENABLE();
  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_GPIOB_CLK_ENABLE();

  /*Configure GPIO pin Output Level */
  HAL_GPIO_WritePin(GPIOC, RTOS_ALIVE_Pin|TX_TRIG_Pin, GPIO_PIN_RESET);

  /*Configure GPIO pin Output Level */
  HAL_GPIO_WritePin(GPIOA, DUT_ON_Pin|DUT_IDLE_Pin|DUT_FAULT_Pin, GPIO_PIN_RESET);

  /*Configure GPIO pin Output Level */
  HAL_GPIO_WritePin(ISR_ACTIVE_GPIO_Port, ISR_ACTIVE_Pin, GPIO_PIN_RESET);

  /*Configure GPIO pins : RTOS_ALIVE_Pin TX_TRIG_Pin */
  GPIO_InitStruct.Pin = RTOS_ALIVE_Pin|TX_TRIG_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;
  HAL_GPIO_Init(GPIOC, &GPIO_InitStruct);

  /*Configure GPIO pins : DUT_ON_Pin DUT_IDLE_Pin DUT_FAULT_Pin */
  GPIO_InitStruct.Pin = DUT_ON_Pin|DUT_IDLE_Pin|DUT_FAULT_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;
  HAL_GPIO_Init(GPIOA, &GPIO_InitStruct);

  /*Configure GPIO pin : ISR_ACTIVE_Pin */
  GPIO_InitStruct.Pin = ISR_ACTIVE_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;
  HAL_GPIO_Init(ISR_ACTIVE_GPIO_Port, &GPIO_InitStruct);

  /* USER CODE BEGIN MX_GPIO_Init_2 */

  /* USER CODE END MX_GPIO_Init_2 */
}

/* USER CODE BEGIN 4 */
/* Called in USART1 ISR or with USART1 masked by taskENTER_CRITICAL. */
static void update_fault_signal(void)
{
  if (transport_fault || thermostat_fault)
  {
    SIGNAL_HIGH(DUT_FAULT);
  }
  else
  {
    SIGNAL_LOW(DUT_FAULT);
  }
}

/* USART1 receives continuously; only the task transmits on USART2. */
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart)
{
  SIGNAL_HIGH(ISR_ACTIVE);
  BaseType_t wake = pdFALSE;
  if (huart->Instance == USART1)
  {
    SIGNAL_LOW(DUT_IDLE);
    /* This HAL may invoke RxCplt before ErrorCallback for a bad byte.
       Do not re-arm here in that case: it would erase HAL's ErrorCode. */
    if (huart->ErrorCode == HAL_UART_ERROR_NONE)
    {
      UartRxItem item = {rx_epoch, rx_byte};
      HAL_StatusTypeDef status = HAL_UART_Receive_IT(&huart1, &rx_byte, 1U);
      rx_rearm_needed = (status != HAL_OK);
      if (status != HAL_OK || xQueueSendFromISR(uartRxQueue, &item, &wake) != pdPASS)
      {
        ++rx_epoch;
        transport_fault = 1U;
        update_fault_signal();
      }
      else
      {
        /* A valid byte, successful re-arm and enqueue recover the fault. */
        transport_fault = 0U;
        update_fault_signal();
      }
    }
  }
  portYIELD_FROM_ISR(wake);
  SIGNAL_LOW(ISR_ACTIVE);
}

void HAL_UART_ErrorCallback(UART_HandleTypeDef *huart)
{
  SIGNAL_HIGH(ISR_ACTIVE);
  if (huart->Instance == USART1)
  {
    SIGNAL_LOW(DUT_IDLE);
    transport_fault = 1U;
    update_fault_signal();
    ++rx_epoch;
    /* USART1 is interrupt-only, not DMA: abort also handles HAL_BUSY
       after non-blocking framing/noise/parity errors. */
    HAL_UART_AbortReceive(&huart1);
    __HAL_UART_CLEAR_OREFLAG(&huart1);
    rx_rearm_needed = (HAL_UART_Receive_IT(&huart1, &rx_byte, 1U) != HAL_OK);
  }
  SIGNAL_LOW(ISR_ACTIVE);
}

/* USER CODE END 4 */

/* USER CODE BEGIN Header_StartDefaultTask */
/**
  * @brief  Function implementing the defaultTask thread.
  * @param  argument: Not used
  * @retval None
  */
/* USER CODE END Header_StartDefaultTask */
void StartDefaultTask(void *argument)
{
  /* USER CODE BEGIN 5 */
  (void)argument;
  uint8_t packet[2];
  uint8_t used = 0U;
  uint32_t packet_epoch = 0U;
  UartRxItem item;

  SIGNAL_LOW(DUT_ON);
  SIGNAL_LOW(DUT_FAULT);
  taskENTER_CRITICAL();
  rx_rearm_needed = (HAL_UART_Receive_IT(&huart1, &rx_byte, 1U) != HAL_OK);
  if (rx_rearm_needed)
  {
    transport_fault = 1U;
    update_fault_signal();
  }
  taskEXIT_CRITICAL();

  for (;;)
  {
    /* Serialize idle indication and receive recovery against USART1 ISR. */
    taskENTER_CRITICAL();
    if (rx_rearm_needed)
    {
      HAL_UART_AbortReceive(&huart1);
      __HAL_UART_CLEAR_OREFLAG(&huart1);
      rx_rearm_needed = (HAL_UART_Receive_IT(&huart1, &rx_byte, 1U) != HAL_OK);
    }
    if (uxQueueMessagesWaiting(uartRxQueue) == 0U)
    {
      SIGNAL_HIGH(DUT_IDLE);
    }
    taskEXIT_CRITICAL();

    if (xQueueReceive(uartRxQueue, &item, UART_RX_RETRY_TICKS) != pdPASS)
    {
      continue;
    }
    SIGNAL_LOW(DUT_IDLE);

    /* Never join bytes across a detected UART error or queue overflow. */
    if (item.epoch != rx_epoch)
    {
      used = 0U;
      continue;
    }
    if (item.epoch != packet_epoch)
    {
      used = 0U;
      packet_epoch = item.epoch;
    }
    if (used == 0U && item.byte != LOOP_HEADER && item.byte != DEMO_HEADER)
    {
      continue;
    }
    packet[used++] = item.byte;
    if (used != sizeof(packet))
    {
      continue;
    }
    used = 0U;
    if (packet_epoch != rx_epoch)
    {
      continue;
    }

    /* Thermostat outputs persist until the next temperature packet.
       Loopback packets never change thermostat state. */
    if (packet[0] == DEMO_HEADER)
    {
      taskENTER_CRITICAL();
      thermostat_fault = (packet[1] > 150U);
      if (packet[1] >= 70U && !thermostat_fault)
      {
        SIGNAL_HIGH(DUT_ON);
        packet[1] = 3U;
      }
      else
      {
        SIGNAL_LOW(DUT_ON);
        packet[1] = thermostat_fault ? 1U : 2U;
      }
      update_fault_signal();
      taskEXIT_CRITICAL();
    }
    SIGNAL_HIGH(TX_TRIG);
    HAL_StatusTypeDef status = HAL_UART_Transmit(&huart2, packet, sizeof(packet), 20U);
    SIGNAL_LOW(TX_TRIG);
    if (status != HAL_OK)
    {
      taskENTER_CRITICAL();
      transport_fault = 1U;
      update_fault_signal();
      taskEXIT_CRITICAL();
    }
  }

/* USER CODE END 5 */
}

/* USER CODE BEGIN Header_StartTask02 */
/**
* @brief Function implementing the ledTask thread.
* @param argument: Not used
* @retval None
*/
/* USER CODE END Header_StartTask02 */
void StartTask02(void *argument)
{
  /* USER CODE BEGIN StartTask02 */
  (void)argument;
  for (;;)
  {
    BSP_LED_Toggle(LED2);
    HAL_GPIO_TogglePin(RTOS_ALIVE_GPIO_Port, RTOS_ALIVE_Pin);
    osDelay(104);
  }
  /* USER CODE END StartTask02 */
}

/**
  * @brief  Period elapsed callback in non blocking mode
  * @note   This function is called  when TIM6 interrupt took place, inside
  * HAL_TIM_IRQHandler(). It makes a direct call to HAL_IncTick() to increment
  * a global variable "uwTick" used as application time base.
  * @param  htim : TIM handle
  * @retval None
  */
void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim)
{
  /* USER CODE BEGIN Callback 0 */

  /* USER CODE END Callback 0 */
  if (htim->Instance == TIM6)
  {
    HAL_IncTick();
  }
  /* USER CODE BEGIN Callback 1 */

  /* USER CODE END Callback 1 */
}

/**
  * @brief  This function is executed in case of error occurrence.
  * @retval None
  */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  /* User can add his own implementation to report the HAL error return state */
  __disable_irq();
  while (1)
  {
  }
  /* USER CODE END Error_Handler_Debug */
}
#ifdef USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
