package main

import (
	"context"
	"crypto/sha256"
	"fmt"
	"log"
	"sort"
	"strings"
	"time"

	"github.com/egoist/mygo"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
	"github.com/moby/moby/client"
)

const maxContainers = 20_000

type container struct {
	ID, Names, Image, State, Status string
}

var columns = []ui.TableColumn{
	{Title: "Name", Width: 250, MinWidth: 100},
	{Title: "Image", MinWidth: 150},
	{Title: "State", Width: 110},
	{Title: "Status", Width: 230},
}

func view() {
	c := ui.Current()
	rows := ui.NewSignalFunc([]container(nil), nil)
	query := ui.NewSignal("")
	busy := ui.NewSignal(false)
	errorText := ui.NewSignal("")
	filtered := ui.NewMemoFunc(func() []container {
		all := rows.Get()
		q := strings.ToLower(strings.TrimSpace(query.Get()))
		if q == "" {
			return all
		}
		var matches []container
		for _, row := range all {
			if strings.Contains(strings.ToLower(row.Names+" "+row.Image+" "+row.State), q) {
				matches = append(matches, row)
			}
		}
		return matches
	}, nil)

	refresh := func() {
		if busy.Get() {
			return
		}
		busy.Set(true)
		errorText.Set("")
		go func() {
			loaded, err := loadContainers()
			// Publish on the view's UI thread, without invalidating the whole window.
			c.Post(func() {
				busy.Set(false)
				if err != nil {
					errorText.Set(err.Error())
				} else {
					rows.Set(loaded)
				}
			})
		}()
	}

	muted := s.TextColor(s.Palette.TextMuted)
	ui.Column().Style(s.Width(s.Fill), s.Height(s.Fill), s.Padding(24), s.Gap(16)).Children(func() {
		ui.Row().Style(s.Align(s.Center), s.Gap(12)).Children(func() {
			ui.Text("Containers").Style(s.FontSize(26), s.FontWeight(s.Bold), s.Grow(1))
			ui.Text("Go · MyGo 1.0 beta · live Moby API").Style(muted)
		})
		ui.Row().Style(s.Gap(12)).Children(func() {
			ui.TextInput(query).Placeholder("Search name, image or state…").Label("Container search").Style(s.Grow(1))
			ui.Button("Refresh").Disabled(busy).OnClick(refresh)
		})
		ui.Text(func() string {
			if busy.Get() {
				return "Loading…"
			}
			return fmt.Sprintf("%d / %d containers · all states", len(filtered.Get()), len(rows.Get()))
		}).Style(muted)
		ui.Show(func() bool { return errorText.Get() != "" }, func() {
			ui.Text(errorText).Style(s.TextColor(s.Palette.Danger))
		})
		ui.Table(filtered, func(row container) string { return row.ID }, columns, func(row container, col int) {
			values := [4]string{row.Names, row.Image, row.State, row.Status}
			text := ui.Text(values[col]).Style(s.SingleLine(true))
			if col == 2 && row.State == "running" {
				text.Style(s.TextColor(s.Palette.Success))
			}
		}).Style(s.Grow(1)).RowLabel(func(row container) string { return row.Names })
		ui.Show(func() bool { return !busy.Get() && errorText.Get() == "" && len(filtered.Get()) == 0 }, func() {
			ui.Text("No matching containers.").Style(muted)
		})
	})
	c.Post(refresh)
}

func loadContainers() ([]container, error) {
	started := time.Now()
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	cli, err := client.New(client.FromEnv)
	if err != nil {
		return nil, err
	}
	defer cli.Close()
	result, err := cli.ContainerList(ctx, client.ContainerListOptions{All: true})
	if err != nil {
		return nil, fmt.Errorf("Docker API: %w", err)
	}
	if len(result.Items) > maxContainers {
		return nil, fmt.Errorf("Docker returned more than %d containers", maxContainers)
	}
	rows := make([]container, 0, len(result.Items))
	ids := make([]string, 0, len(result.Items))
	for _, item := range result.Items {
		names := make([]string, len(item.Names))
		for i, name := range item.Names {
			names[i] = strings.TrimPrefix(name, "/")
		}
		rows = append(rows, container{
			ID: item.ID, Names: strings.Join(names, ", "), Image: item.Image,
			State: string(item.State), Status: item.Status,
		})
		ids = append(ids, item.ID)
	}
	sort.Strings(ids)
	log.Printf("source=moby-api containers=%d ids_sha256=%x elapsed_ms=%d", len(rows), sha256.Sum256([]byte(strings.Join(ids, "\n"))), time.Since(started).Milliseconds())
	return rows, nil
}

func main() {
	mygo.App.WhenReady(func() {
		mygo.Theme.SetSource(mygo.ThemeDark)
		mygo.NewWindow(mygo.WindowOptions{
			Title: "FerryDock · MyGo 1.0 beta · live Docker", Width: 1000, Height: 680, Content: ui.View(view),
		})
	})
	if err := mygo.App.Run(); err != nil {
		log.Fatal(err)
	}
}
