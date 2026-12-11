# frozen_string_literal: true

# Override of Terminus (0.84/0.85) app/views/screens/interrupts/sleep/show.rb:
# exposes the device (wake time + battery) and tomorrow's forecast to the sleep template.
module Terminus
  module Views
    module Screens
      module Interrupts
        module Sleep
          # The show view.
          class Show < Interrupts::Show
            expose :device

            # Tomorrow's forecast from the weather extension's Open-Meteo data. The extension is found by
            # name: SIDINGS_WEATHER_EXTENSION (default "sidings_weather", the name tools/setup.py imports).
            expose :forecast do
              name = ENV.fetch("SIDINGS_WEATHER_EXTENSION", "sidings_weather")
              ext = Hanami.app["repositories.extension"].all.find { |e| e.name == name }
              next nil unless ext

              exchange = Hanami.app["repositories.extension_exchange"].where(extension_id: ext.id).first
              daily = exchange&.data&.dig("source_1", "daily")
              next nil unless daily
              day = Date.today + 1
              i = daily["time"].index day.to_s
              next nil unless i

              code = daily["weather_code"][i].to_i
              {code:, day: day.strftime("%A"), cond: case code
                      when 0, 1 then "Sunny"
                      when 2 then "Partly cloudy"
                      when 3 then "Cloudy"
                      when 45, 48 then "Foggy"
                      when 51..57 then "Drizzle"
                      when 61..67 then "Rain"
                      when 80..82 then "Showers"
                      when 95..99 then "Storms"
                      else "Mixed"
                    end,
               hi: daily["temperature_2m_max"][i].round, lo: daily["temperature_2m_min"][i].round,
               rain: daily["precipitation_probability_max"][i].to_i}
            rescue StandardError
              nil
            end
          end
        end
      end
    end
  end
end
